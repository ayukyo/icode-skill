# ADR-0002：本地 MCP 传输适配器（FastMCP / Node proxy / CLI）

- 状态：已接受（2026-12-11）
- 相关：`mcp/icode-local/cli.py`、`mcp/icode-local/adapter.py`、`references/mcp_per_step.md`、`references/environment_diagnostics.md`

## 背景

`icode-local` 的业务函数是同步 Python 函数，但默认通过 FastMCP 暴露。FastMCP 的 asyncio 事件循环在 Windows 上用 `socket.socketpair()` 创建自管道，本质是回环 TCP。VPN、TUN 代理或终端安全软件拦截 `127.0.0.1`/`::1` 时，服务会在 `initialize` 前挂起。

P0 已加入 `ensure_event_loop_support` fail-fast 和同步 CLI/worker，使工作流可以声明降级继续。缺口是：被拦宿主上仍没有原生 MCP 工具可见性；安装器仍会注册一个无法启动的 FastMCP 服务；开源用户可能遇到同样问题。

## 决策

采用“业务核心 + 可替换传输适配器”：

```text
Python domain: server.py + 五个成员模块（唯一业务实现）
  ├─ FastMCP adapter        # 回环正常，默认
  ├─ Node MCP proxy         # 回环被拦且 Node/npm 可用
  └─ CLI / worker           # 最终兜底，任何环境可用
```

1. **FastMCP 保留为默认**。回环正常时不改变现有行为。
2. **Node proxy 只在回环被拦（或显式覆盖）时启用**。它读取安装时生成的 `tools_schema.json`，通过官方 `@modelcontextprotocol/sdk` 的 low-level `Server` 暴露与 FastMCP 完全相同的工具名、JSON Schema、annotations 和 outputSchema；`tools/call` 按行转发给现有 `cli.py worker`。Node/libuv 不依赖回环。
3. **CLI 是最终兜底**。回环被拦且 Node/npm 不可用时，不注册坏服务；注销受管条目、打印 CLI 路径，并在 doctor/install 中声明 `adapter=cli`。
4. **schema 在安装时生成，缺失时回退**。`cli.py --compact dump-manifest` 输出 `tools_schema.json`（含 `contract_version`），Node proxy 启动时优先读取并校验；文件缺失/损坏时回退到同一命令重新生成，避免纯技能 sync 后丢失生成文件。
5. **错误语义与 FastMCP 对齐**。工具返回的 `error_code` 作为正常 structuredContent 返回（`isError=false`）；worker 传输/参数/异步边界错误映射为 `isError=true`。异步工具 `health_probe_python_server` 明确返回 `requires_event_loop`。
6. **adapter 元数据进入导出条目**。`_meta.adapter=fastmcp|node|cli`、`adapter_version`、`python`、`node`；归属比对继续忽略 `_meta`。adapter 切换按受管替换处理：备份、原子写、回读；新条目验证后再注销旧条目，失败回滚。
7. **P1 只覆盖 `icode-local`**。其他 Python MCP 复用同一模式留到 P1.5；不启动纯 Python lite MCP（P2 备胎）。
8. **Node 依赖使用官方 SDK + pinned lock**。安装时 `npm ci --omit=dev`；npm 失败或缺失则回退 CLI。新文件放在 `mcp/icode-local`（mcp 组件），不增加 core 200 文件预算。

## 选择矩阵

| Python | loopback | Node + npm | 选择 | 注册行为 |
|---|---|---|---|---|
| 缺失 | 任意 | 任意 | 无本地 MCP | 现有降级 |
| 可用 | 正常 | 任意 | FastMCP | 当前行为 |
| 可用 | 被拦 | 可用 | Node proxy | 注册 node 条目 |
| 可用 | 被拦 | 不可用 | CLI | 注销受管条目，打印 CLI 路径 |
| 可用 | 探测超时/未知 | 可用 | Node proxy | 保守选择 |
| 可用 | 探测超时/未知 | 不可用 | CLI | 保守选择 |

支持 `ICODE_LOCAL_ADAPTER=auto|fastmcp|node|cli` 强制覆盖；`node` 覆盖在 Node/npm 缺失时失败关闭。

## 后果

- 被拦宿主可以获得 28 个原生工具；同步工具正常调用，异步工具返回明确错误。
- 健康宿主行为不变；FastMCP 仍是默认，性能不变。
- 新增 Node 运行时仅用于 node adapter；无 Node 时 CLI 仍可用。
- `mcp_doctor` 需要识别、修复、探测 node 条目；adapter=node/cli 时 loopback 被拦不再计为问题。
- 安装流程必须处理 adapter 切换的备份/回读/回滚，不能把“注册成功”当作“服务可用”。
- 核心发行仍为 200 文件；node 源码/lock/schema 进入 mcp 组件。
- `node_modules` 是安装/同步保留的运行时目录，不进入 Git 或发行包；纯技能 sync 不会删除已安装的 proxy 依赖。
- P1.3 的 CLI-only 自动注销受 `install_reconcile` 的 all-desired 校验限制：当前安装器在 fastmcp 与 node 都不可用时保留 FastMCP fail-fast 并打印 CLI 路径；自动注销与 doctor 中性状态留作后续 reconcile 扩展。
