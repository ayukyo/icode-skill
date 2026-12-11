# 环境诊断与现场验证登记

## 四层事实

| 层 | 检查方式 | 结论边界 |
|---|---|---|
| 源码 | 当前仓库与 `SKILL.md` | 源码存在不表示安装已更新 |
| 安装 | `mcp_doctor.py --source <源码根>` 的核心文件 SHA-256 | 仅覆盖 `CORE_RESOURCES` 声明的核心资源；完整发行资源校验仍用 `check_skill_installation.py` 的受支持平台与官方同步校验 |
| 注册 | JSON `mcpServers` / Codex TOML `mcp_servers` 与导出条目静态比对 | `static_ok` 只检查启动命令与平台形态，不证明依赖包、握手或远端服务正常 |
| 会话 | 重载后真实工具发现与调用 | 同步文件、正确注册和 MCP 已加载分别报告；静态工具始终返回 `unverified` |

## 只读诊断

```bash
python3 tools/mcp_doctor.py --json
python3 tools/mcp_doctor.py --source <源码根> --installed <安装根> --json
python3 tools/mcp_doctor.py --config <宿主JSON> --entries-dir <导出目录> --ticket-dir <明确工单目录> --json
```

Windows 可使用 `py -3`。默认读取 Claude JSON，以及已存在的 CodeBuddy/WorkBuddy JSON 和 `~/.codex/config.toml`；`.toml` 使用 `mcp_servers`，JSON 使用 `mcpServers`。Python 3.11 以上用标准库 tomllib，Python 3.10 可用 health MCP 条件依赖 tomli；两者均不可用时报告 `toml_parser_unavailable`，不当作空配置或健康。`--config` 可重复并替换默认配置集合。`--source` 未传时不做安装比较；传入后默认检查检测到的三个技能根，`--installed` 可重复指定范围。

默认退出 0 表示查询已完成，问题数见 `summary.problems`；`--strict` 在有问题时退出 1。参数错误退出 2。所有输出为 schema_version=1 JSON。不读取/回传密钥字段值、命令参数或环境变量值，不启动注册命令、不下载依赖、不写配置、不生成备份。配置与单文件读取上限 4 MiB，默认最多 100 项服务；无法完整读取时保留问题，不宣称健康。

分类包含 `foreign_os`、`command_not_found`、`stale_entrypoint`、`wrapper_shebang`、`missing`、`invalid_entry`；`drift` 与 `different_fields` 单独展示。健康条目（`static_ok`/`disabled`/`remote_unprobed`）的 env/cwd 差异按宿主定制展示，不计入 `summary.problems`；非中性状态仍计入。

Windows 上 asyncio 用 `socket.socketpair()` 创建事件循环自管道。VPN/TUN 代理或终端安全软件拦截 `127.0.0.1`/`::1` 时，所有 Python FastMCP 服务会在 `initialize` 前挂起，宿主只报连接超时。`runtime_inventory()` 的 `loopback` 项与各服务启动守卫会提前返回 `ICODE_MCP_LOOPBACK_BLOCKED`（退出码 78）；此时需恢复回环或对相关进程加排除，重启宿主后再验证，不能把静态 `static_ok` 当作运行可用。相对命令名按条目 PATH 或当前进程 PATH 解析，因此结果也受实际宿主启动环境影响。Windows 的绝对 Node + npx-cli.js 还需检查包启动器所用的子进程 `node` 是否可由 PATH 解析；缺失报告 `node_runner_not_found`。修复复用 `platform_entry.py` 的 Node PATH 构造，保留用户其他 env，不通过增加超时掩盖启动失败。`enabled=false` / `disabled=true` 标为 disabled；`remote_unprobed`、`relative_command_unresolved` 等状态不能改写成握手通过。

若安装器选择 node adapter，loopback 被拦不是问题：`diagnose_registration` 的每行 `adapter` 字段显示 `node`，`--fix --only <server> --probe` 可验证共享 Node proxy 的 initialize 握手；该模式适用于 `icode-local`、`cheap-research`、`icode-device-observe`、`icode-mail-observe`。`adapter` 从导出 `_meta.adapter` 或 entry 形态（`server.mjs`/`server.py`）推断。node 条目的 Node 命令可随 `--fix` 重定位；worker 的 Python 路径由安装器生成，`--probe` 只验证 initialize，不替代真实工具调用验收。

若 fastmcp 与 node 都不可用，可使用同一安装目录的同步 CLI 作为声明降级：`python3 mcp/icode-local/cli.py call <tool> --args-json '<json>'`（Windows 用 `.venv\Scripts\python.exe`）。该入口不创建 asyncio 事件循环，直接调用同一业务函数；`health_probe_python_server` 等需要事件循环的工具返回 `requires_event_loop`，不得记为成功。降级留痕见 [mcp_per_step.md](mcp_per_step.md)「降级路径」。

health MCP 提供相同的 `diagnose_registration(host_config, entries_dir=None)`，配置、目录与每个导出文件逐个应用 allowed_roots。CLI 是本机显式诊断入口，不扩展 MCP 的权限。

修复分两类。安装漂移走官方 `scripts/sync-to-global.sh` 预览→apply→摘要/配置/入口复核→二次预览。注册漂移使用 `python3 tools/mcp_doctor.py --fix [--only <name>] [--host <host>] [--node <path>] [--probe]`：`--fix` 必须显式开启，默认仍只读；只处理在导出目录 `~/.claude/icode_data/mcp_entries/` 中有条目的受管 server。修复以导出条目为模板，把 Node 可执行文件及其派生路径（`npx-cli.js`、`env.PATH` 中的 Node 目录、Node 目录下的其他绝对路径）重定位到当前宿主解析出的运行时；不改包路径、不新增 server、不删除其他服务。每次写配置前在同目录生成带时间戳的备份，原子写后回读比对；重写条目必须仍为 `static_ok`。Codex 只通过官方 `codex mcp` CLI 替换，不直接改 TOML。没有导出条目或没有 Node 引用的条目返回 `unmanaged` / `no_node_reference`，提示重装对应子工程。`--probe` 仅在 `--fix` 下可用：对刚修复的条目发起一次有界 `initialize` 握手；配合 `--only <name>` 时也可验证当前已存在但未改写的条目。只回传 `ok`/`timeout`/`spawn_failed`/`invalid_response`，不回传子进程输出。重载宿主后再验证真实工具调用；静态通过和握手成功都不等于当前会话已加载。

## 请求能力与阻断恢复

复用 `icode_control.py action-policy --dir <已绑定工单>` 的 `capability_preflight`。路由器将本次请求实际包含的步骤通过可重复的 `--required-step` 一并传入，例如 `--required-step code --required-step deepcheck --required-step audit`；由宿主自动生成，不要求用户重输步骤或填写确认表。没有显式步骤时仍返回能力概览。能力表示当前后端的控制面入口支持，`runtime_verified=false`，不能替代端口、权限、设备或实际运行验收。

受保护 Git 宿主必须向同一次调用传入实际 candidate provider 和需要的 inspection provider factory。普通本地 CLI 的 local 概览不能代替受保护宿主的结果。当前受保护模式只有 code inspection 已接通，仍需配对 factory；其他业务步骤缺少传播链时返回 `workflow_capability` 和全部不支持步骤。动作投影也不会推荐这些步骤。保留原工单，补齐对应实现后重试；重复授权或改用裸 Git 都不能解决后端能力缺失。

阶段历史无法可靠解析时，投影使用 `state=unknown`，保留写入保护，并给出 `discovery` 中的具体控制文件和 `recovery` 建议。先用已有只读入口核对受影响历史与可信备份；不得删除坏账本、伪造事件或将未知状态当普通无阶段工程。已确定阶段的正常证据/前置阶段不足仍按原门禁报告，不混成发现失败。

## 降级进入交付摘要

`icode_delivery.py --dir <工单>` 的 `environment_observations` 读取 thinking trace 和已有 `.mcp_gate_report.json`，输出记录条数、success/degraded/blocked 计数及 MCP 不可用计数；不回传自由文本原因。thinking 计数包含历史重试，不是唯一步骤数；MCP 来源是已有派生报告，未重新执行其门禁。缺文件为 `untracked`、坏文件为 `partial`、存在降级为 `attention`。

status 与 audit 必须展示该观测，降级原因在原始 trace 本地核实，给出本诊断入口和具体后续动作。观测不改变现有 gate、delivery_verdict 或证据门槛；严格门禁仍按原规则执行。不能把没有 trace 当作零降级或完整验收。

## 现场续跑的收尾对账

completed 只表示主流程结束。后续改代码继续走 patch，只验证走 verify；close_state 已冻结的工单仍需按原合同 reopen，不能绕过。沿用现有 operation、artifact 与 `record-verification`，不新增 field 状态或免哈希通道。

每个实际执行阶段结束时，对照已执行动作与 `verification_runs` / `verification_recorded`：成功、失败和 inconclusive 都按原接口记录；绑定当次候选、environment、真实设备/启动身份、制品、时间窗、日志和 baseline。新轮次使用唯一原始证据路径，保留旧 artifact 内容与回执；受保护产物需改写时先走其既有重开/重审流程。

`record-verification --request-id <唯一键>` 的重放只保证相同登记幂等，不能据此再次执行部署/OTA。历史 HANDOFF/现场文本仅是候选线索，先核对原始日志；登记时间不能冒充历史执行时间，不能从文字“成功”补造受信回执。证据不足保留债务，不自动升级 verified。关闭前补录仅限现有 `--close-repair` 合同，不能将其用作通用现场入口。

收尾输出实际阶段、登记 run_id/证据路径、未登记或缺身份项、剩余验证债务、开放操作和下一步。暂停监控保持暂停，未知宿主进程映射保持未知；只读查询失败明确写“状态不可验证”。
