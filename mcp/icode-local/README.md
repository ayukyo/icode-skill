# icode-local

以一个 Python/FastMCP 进程提供五个本地模块的 27 个前缀工具及静态 `describe_capabilities`。业务代码仍在原兄弟目录，首次实际调用才加载，不启动旧 MCP 子进程。健康模块显式动态探针仍按原 trusted roots 规则执行。

`ICODE_LOCAL_CONFIG` 指向统一配置文件，格式为：

```json
{"module_configs":{"workspace":"/absolute/original/workspace/config.json"}}
```

模块键为 `workspace`、`evidence`、`index`、`health`、`policy`。各值仅引用原配置路径，独立保留 allowed roots、trusted roots 和索引 data dir；不合并配置权限。相对路径以统一配置文件目录为基准。显式原模块配置环境变量优先。未配置的模块读取原兄弟目录的 `config.json`，缺省时沿用原 defaults；显式指定的缺失、损坏或空路径配置均失败关闭。

迁移会拒绝原配置中依赖工作目录的相对 allowed roots、trusted roots 和 data dir。自定义相对 policy_file 在原业务目录发生迁移时也拒绝；标准 `policy.json` 仅在旧新权限等价时可使用新位置。请先在原配置中明确绝对路径，再重试。配置文件引用本身仍可按统一 profile 目录解析相对路径。

绝对路径也不能引用旧模块即将归档的 `.venv`、`.cache` 或 `__pycache__` 子树。preflight 会检查统一 profile、模块配置文件本身，以及活动索引 data_dir 和 policy_file；发现依赖后停止，不移动用户数据。父收敛器在归档前再次检查，避免准备之后配置变化造成数据库或规则文件失联。普通业务目录中的 `.cache` 不会仅因同名被禁止。

活动配置即使命名为 `config.example.json` 或其它发行文件，也不能在发布源码时被内容不同的文件覆盖。preflight 与实际 staging 均检查这些路径；发现冲突时停止，保留原配置与权限。`config.json` 的既有保留规则继续有效，policy 默认文件仅允许不改变权限的 transport 元数据更新。

安装继续使用共享 Python 安装器，只创建一份 venv。直接运行子安装器也会同步五个兄弟业务源码目录，保留原 config.json 和 runtime；`--full` 仅重建统一服务的 venv，保留统一 profile。父安装器将所选宿主冻结到 `ICODE_MCP_SELECTED_HOSTS`（逗号分隔）；独立安装默认 `claude`。准备接口：

```sh
python profile.py preflight --target /absolute/mcp/icode-local --hosts claude,codex
python profile.py setup-profile --target /absolute/mcp/icode-local --hosts claude,codex
```

`preflight` 只读，可用于首次安装不存在的目标目录。`setup-profile` 在注册前原子写入路径引用。两者只读取所选宿主，优先使用旧注册的原模块配置环境变量，其次从明确的原 Python 入口推导默认配置。宿主路径冲突时拒绝迁移，可逐宿主迁移到独立安装目录。原配置正文不复制、不写入日志。旧目录中可能被发行覆盖的 policy 权限若与新发行不一致，也拒绝迁移，须先将自定义规则放到独立配置数据位置。旧注册的退出由父收敛器在新注册验证后处理。

## 无事件循环运行（CLI / worker）

当宿主 loopback 被拦截、FastMCP 无法在 `initialize` 前启动时，用同一份业务函数提供同步入口：

```sh
# POSIX
.venv/bin/python cli.py list
.venv/bin/python cli.py schema workspace_inspect_workspace
.venv/bin/python cli.py call workspace_describe_capabilities
.venv/bin/python cli.py call workspace_inspect_workspace --args-json '{"path":"/absolute/path"}'
.venv/bin/python cli.py dump-manifest > /tmp/icode-local-tools.json

# Windows
.venv\Scripts\python.exe cli.py call workspace_describe_capabilities
```

`call` 输出与 MCP 结构化返回一致；结果含 `error_code` 时退出码为 1，工具名/参数错误为 2。`worker` 是给适配器用的按行 JSON 协议（非用户入口；`ok=true` 表示调用完成，工具级失败看 `result.error_code`），`dump-manifest` 输出带 `inputSchema`/`outputSchema`/annotations 的完整契约。`health_probe_python_server` 需要 asyncio 事件循环；loopback 被拦时返回 `requires_event_loop`，应在回环恢复后通过 MCP/CI 验证。自定义统一服务配置用 `ICODE_LOCAL_CONFIG` 环境变量，或在子命令前加 `--config <path>`。

## Node MCP proxy（回环被拦 + Node）

当回环被拦但 Node/npm 可用时，安装器选择 `node` adapter：共享 Node proxy（`mcp/_lib/node-proxy`）读取 `tools_schema.json`（缺失或损坏时从 `cli.py dump-manifest` 重新生成），暴露同样的 28 个工具，并把 `tools/call` 转发给 `cli.py worker`。业务逻辑仍在 Python，proxy 只做传输。同一份代理也被 `cheap-research`、`icode-device-observe`、`icode-mail-observe` 复用，`npm ci` 只需执行一次。

```sh
# 安装器自动选择；也可显式覆盖
ICODE_LOCAL_ADAPTER=node bash install.sh

# 安装器内部步骤（手动诊断用）
.venv/bin/python adapter.py select --target .
.venv/bin/python adapter.py write-schema --target .
.venv/bin/python adapter.py prepare-node --target .
.venv/bin/python adapter.py entry --target . --python .venv/bin/python
```

选择规则：回环正常 → `fastmcp`；回环被拦 + Node/npm 可用 → `node`；两者都不可用 → 保留 FastMCP fail-fast 并打印 CLI 路径。`adapter.py select --format value` 输出当前选择；`mcp_doctor --json` 的 `adapter` 字段和 `--probe` 可验证已注册类型。`npm ci` 安装到 `mcp/_lib/node-proxy/node_modules`，安装/同步流程会保留该运行时目录；Windows 用 `.venv\Scripts\python.exe`。

验证命令（需安装 requirements）：

```sh
python -m unittest discover -s mcp/icode-local/tests -v
python mcp/icode-local/tests/verify_stdio.py
```

stdio 验证采用临时 HOME，30 秒外层进程超时和 20 秒协议超时；检查 28 工具及有界代表调用。原 Windows 环境若 asyncio 的 socketpair 不可用，会明确报告超时，需在可用的 Python/WSL 环境验证，不能据此声明原宿主已验收。
