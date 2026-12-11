# ADR-0002：本地 MCP 传输适配器（FastMCP / Node proxy / CLI）

- 状态：已接受（2026-12-11，2026-12-12 扩展到全部本地 Python MCP）
- 相关：`mcp/icode-local/adapter.py`、`mcp/_lib/transport_adapter.py`、`mcp/_lib/fastmcp_worker.py`、`mcp/_lib/node-proxy/`、`references/mcp_per_step.md`、`references/environment_diagnostics.md`

## 背景

本地 Python MCP 的业务函数本身是普通 Python，但默认通过 FastMCP 暴露。FastMCP 的 asyncio 事件循环在 Windows 上用 `socket.socketpair()` 创建自管道，本质是回环连接。VPN、TUN 代理或终端安全软件拦截 `127.0.0.1`/`::1` 时，服务会在 `initialize` 前挂起；实测该环境里 `asyncio.new_event_loop()` 本身也会阻塞。

P0 已加入 `ensure_event_loop_support` fail-fast 和 `icode-local` 的同步 CLI/worker，使工作流可以声明降级继续。P1 为 `icode-local` 增加了 Node MCP proxy。本版本把同一模式推广到 `cheap-research`、`icode-device-observe`、`icode-mail-observe`，并抽出共享代理与通用 worker。

## 决策

采用“业务核心 + 可替换传输适配器”：

```text
每个 server.py（唯一业务实现）
  ├─ FastMCP adapter        # 回环正常，默认
  ├─ Node MCP proxy         # 回环被拦且 Node/npm 可用（共享 _lib/node-proxy）
  └─ CLI / worker           # icode-local 最终兜底；其他服务无独立 CLI
```

1. **FastMCP 保留为默认**。回环正常时不改变现有行为。
2. **Node proxy 只在回环被拦（或显式覆盖）时启用**。共享代理 `mcp/_lib/node-proxy` 读取每个服务安装时生成的 `tools_schema.json`，通过官方 `@modelcontextprotocol/sdk` 的 low-level `Server` 暴露与 FastMCP 相同的工具名、JSON Schema、annotations 和 outputSchema；`tools/call` 按行转发给 Python worker。Node/libuv 不依赖回环。
3. **两类 worker**：
   - `icode-local/cli.py worker`：保持同步语义，异步工具明确标记并拒绝；
   - `mcp/_lib/fastmcp_worker.py worker`：通用 FastMCP worker。同步工具直接调用；声明为 async 但从不 `await` 的工具通过一次 `send(None)` 完成；真正需要事件循环的工具返回稳定的 `requires_event_loop` 错误，不挂起。
4. **schema 在安装时生成，缺失时回退**。`icode-local` 用 `cli.py --compact dump-manifest`；其他服务用 `fastmcp_worker.py manifest`。Node proxy 启动时优先读取并校验 `tools_schema.json`；文件缺失/损坏时用入口里的 `ICODE_LOCAL_SCHEMA_COMMAND` 重新生成，避免纯技能 sync 后丢失生成文件。
5. **错误语义与 FastMCP 对齐**。工具返回的 `error_code` 作为正常 structuredContent 返回（`isError=false`）；worker 传输/参数/事件循环边界错误映射为 `isError=true`。
6. **adapter 元数据进入导出条目**。`_meta.adapter=fastmcp|node|cli`；归属比对继续忽略 `_meta`。adapter 切换按受管替换处理：备份、原子写、回读；新条目验证后再注销旧条目，失败回滚。
7. **Node 依赖使用官方 SDK + pinned lock**。安装时在共享 `_lib/node-proxy` 执行一次 `npm ci --omit=dev`；npm 失败或缺失时回退。共享代理放在 `mcp/_lib`（mcp 组件），不增加 core 200 文件预算。
8. **范围**：`icode-local` 支持 fastmcp/node/cli 三态；`cheap-research`、`icode-device-observe`、`icode-mail-observe` 支持 fastmcp/node 两态，无 Node 时保留 FastMCP fail-fast（它们没有独立 CLI）。

## 选择矩阵

| Python | loopback | Node + npm | 选择 | 注册行为 |
|---|---|---|---|---|
| 缺失 | 任意 | 任意 | 无本地 MCP | 现有降级 |
| 可用 | 正常 | 任意 | FastMCP | 当前行为 |
| 可用 | 被拦 | 可用 | Node proxy | 注册 node 条目 |
| 可用 | 被拦 | 不可用 | CLI（icode-local）/ FastMCP fail-fast（其他） | 注销或保留受管条目 |
| 可用 | 探测超时/未知 | 可用 | Node proxy | 保守选择 |
| 可用 | 探测超时/未知 | 不可用 | CLI / FastMCP fail-fast | 保守选择 |

支持 `ICODE_LOCAL_ADAPTER=auto|fastmcp|node|cli`（`icode-local`）与 `ICODE_MCP_ADAPTER=auto|fastmcp|node|cli`（其他三个服务）强制覆盖；`node` 覆盖在 Node/npm 缺失时失败关闭。

## 后果

- 被拦宿主上，`icode-local`、`cheap-research`、`icode-device-observe`、`icode-mail-observe` 都能获得原生 MCP 工具可见性；同步工具正常调用，真正需要事件循环的工具返回明确错误。
- `cheap-research` 的本地确定性工具可完整使用；LLM/fetch 工具在 provider 已配置且需要 `await` 时返回 `requires_event_loop`，提示改用回环可用的宿主或 FastMCP。
- 健康宿主行为不变；FastMCP 仍是默认，性能不变。
- 共享代理只安装一份 `node_modules`，避免每个服务复制 SDK；`node_modules` 是安装/同步保留的运行时目录，不进入 Git 或发行包。
- `mcp_doctor` 识别、修复、探测 node 条目；adapter=node 时 loopback 被拦不再计为问题。
- `icode-local` 的 CLI-only 自动注销仍受 `install_reconcile` 的 all-desired 校验限制；自动注销与 doctor 中性状态留作后续 reconcile 扩展。
