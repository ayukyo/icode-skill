# 步骤 install — ICODE / 共享技能 / MCP 一键安装（独立步骤）

**命令**: `/icode install`
**产出**: 所选宿主的 ICODE 与共享技能目录；ICODE 自管 DOCX Python runtime 与兼容渲染器；可选 MCP 注册和运行环境
**会话**: 主会话
**定位**: **独立步骤**，不创建 `.icode_output_N/`、不写 `.ico_metadata.json`、不参与 1~6 流程推进。与 `doc` / `docx` / `status` / `list` 并列。

## 用途

`/icode install` 是开源用户的统一安装入口：先安装或更新 ICODE 本体，再按 `skill-packs/manifest.json` 安装全部顶层共享技能，最后安装所选 MCP。新 clone、本机升级、新机器和 CI 初始化均使用同一入口；`mcp/install.sh` 只保留为 MCP 专项维护入口。

**解释器要求：ICODE 控制面最低为 Python 3.10。** 根安装器会探测并复用一个通过版本检查的解释器；若设置了 `ICODE_PYTHON_BIN`，该值必须指向可运行的 Python 3.10+，否则安装立即失败。macOS/Linux 可在运行前设置 `export ICODE_PYTHON_BIN="$(command -v python3.12)"`；Windows 可指定 Python 3.10+ 的可执行文件路径。不要让安装器或后续控制面命令落到低于 3.10 的系统默认 `python3`。

重装按当前发行收敛已退役的受管项：共享技能保留既有 `.icode-skill-owner.json` 格式，以独立发布摘要判断是否被用户改写；可安全退役的整项移入扫描根外的 `.icode-skill-archive`。缺历史摘要、归属不明或已改写项保留并报告冲突。MCP 按每宿主注册摘要回执识别归属，旧版本仅在实际注册与导出 entry 完整一致时接管；先验证所选新版全部注册，再注销退役项，并将配置/运行时归档到 `~/.local/state/icode/mcp-install/`。回执不保存凭据正文。

根安装器在源码同步前规划 MCP 变更，保留旧入口直到新版安装成功；失败不注销旧注册。`--preview` 零写入，`--basic` 不修改 MCP 注册/回执；内部安装器的 `--no-delete` 保留退役项。单 MCP 维护只处理该项及清单明确声明的替代成员：安装 `icode-local` 可迁移其五个旧模块，不能清理其他服务。被统一服务复用的业务代码和原配置保留，旧虚拟环境/缓存与恢复快照归档到扫描根外。未选择宿主、自建服务和用户修改不会被作为受管退役自动清理。普通 `sync-to-global.sh` 只同步技能并保留旧 MCP 代码，不代替 MCP 安装收敛。真实配置冲突、注册验证或归档失败必须明确报告；不得把配置已写入当作宿主已重载，也不得自动杀死其他会话进程。

**内置能力与独立 Skill 的安装边界**：`tools/evidence_intake.py`、`tools/email_intake.py`、`tools/document_intake.py`、`tools/media_router.py`、`tools/icode_crosscheck.py`、`debug_catalog.py`、`runtime_baseline.py`、`verification_debt.py`、`learn.py`、`scripts/submission_guard.py handoff` 及 `steps/learn.md` / `steps/crosscheck.md` 都属于 ICODE 本体，随 ICODE 目录一次复制到所选宿主，**不**写入 `skill-packs/manifest.json`。manifest 声明当前 17 个需要在技能根顶层独立发现的跨项目共享 Skill（含邮件证据与 MCU 软硬件契约审计）；`--client all` 会同时安装到 Claude Code、Codex，并检测到对应目录时追加 CodeBuddy（共享 Claude 技能根）与 WorkBuddy（独立 `~/.workbuddy/skills` 根），各自只增加独立命令桥和 MCP 配置。

**当前 9 个默认 MCP**（以 `mcp/servers.json` 为准）：

| MCP | 形态 | 对 icode 工作流的增益 | KEY |
|---|---|---|---|
| **sequential-thinking** | npm | 分级思考 reasoning gate（L2/L3 步骤才用，本步骤 L0 不用） | ❌ |
| **vision-bridge** | Python venv | 图片/视频理解（步骤 0 init/6 audit） | ✅ 推荐装（需配三件套） |
| **memory** | npm | 跨工单记忆 | ❌ |
| **context7** | npm | 库文档实时查询，步骤 0/1/4 | ❌ |
| **playwright** ⚠️ | npm | 浏览器自动化，步骤 5/6（**仅前端项目**） | ❌ |
| **cheap-research** | Python venv | 便宜 LLM 推理降本（各步骤正文执行点的候选/压缩/结构化提取子任务），未装走 Agent(model="haiku") 兜底 | ✅ 推荐装（LLM 类工具需配三件套；本地/网络类工具不依赖） |
| **icode-local** | 一份 Python venv（adapter: fastmcp/node/cli） | workspace/evidence/index/health/policy 五模块，28 个聚合及前缀工具 | ❌ |
| **icode-device-observe** | Python venv | 命名 profile 的 SSH/ADB/fixture 只读设备观测 | ❌ |
| **icode-mail-observe** | Python venv | 可选的无人值守/邮箱范围搜索 IMAP 适配器；普通网页链接直接复用已登录浏览器 | ❌（仅启用 IMAP 时需自行配置邮箱凭据） |

> 完整说明见各 `mcp/<name>/README.md`。**vision-bridge 需配 KEY（三件套）才能用**；cheap-research 分三类 capability——`local` 6 个（describe_capabilities / scan_patterns / trace_refs / validate_migration_ops / parse_project_id / scan_modules）+ `fetch` 1 个（fetch_remote）**不依赖 LLM provider，未配 KEY 也照常可用**，仅 `llm` 8 个（summarize / retrieve_similar / fill_template / extract / propose_repo_facts / diff_summary / generate_filename / select_template）需配三件套。其余无需 KEY 即可安装。
>
> **⚠️ playwright 警告**：24 个工具 schema 永久加载到 system prompt，**非前端项目 token 性价比低**。建议：前端项目保留，全部项目通用时不装。
>
> **loopback 检查**：安装后在目标宿主会话运行 `python3 tools/mcp_doctor.py --json`，查看 `runtime.loopback` 与 `adapter`。若 `available=false` 且 Node/npm 可用，安装器为 `icode-local`、`cheap-research`、`icode-device-observe`、`icode-mail-observe` 选择 `node` adapter（共享 Node proxy 不依赖回环，原生工具仍可见）；`icode-local` 在 node 也不可用时保留 FastMCP fail-fast 并用同步 CLI（`mcp/icode-local/cli.py call ...`）作为声明降级，其余三个服务没有独立 CLI。`ICODE_LOCAL_ADAPTER=fastmcp|node|cli` 覆盖 `icode-local`，`ICODE_MCP_ADAPTER=fastmcp|node|auto` 覆盖其余三个；node 需 Node>=18+npm，npm 失败回退。CLI 不创建事件循环，`health_probe_python_server` 等工具会明确返回 `requires_event_loop`。

## 命令

| 命令 | 行为 |
|---|---|
| `/icode install` | 安装 ICODE、全部共享技能和 9 个默认 MCP；默认只面向 Claude Code |
| `/icode install <name>` | 安装 ICODE、全部共享技能，但只安装指定 MCP |
| `/icode install --client codex` | 安装到 Codex skills 根，生成共享 entry 并只注册所选 Codex 宿主 |
| `/icode install --client codebuddy` | 安装到共享的 Claude skills 根，发布 `~/.codebuddy/commands/icode.md`，并注册 CodeBuddy MCP（`~/.codebuddy/mcp.json`） |
| `/icode install --client workbuddy` | 安装到独立 WorkBuddy skills 根 `~/.workbuddy/skills`，发布 `~/.workbuddy/commands/icode.md`，并注册 WorkBuddy MCP（`~/.workbuddy/mcp.json`） |
| `/icode install --client all` | 安装 Claude Code + Codex；检测到 `~/.codebuddy/` 时同时发布其命令桥并注册 MCP；检测到 `~/.workbuddy/` 时同样追加 WorkBuddy 技能根、命令桥与 MCP |
| `/icode install --basic` | 只安装 ICODE 和共享技能，不创建 MCP 环境或注册项 |
| `/icode install --preview [--client ...]` | 只检查 manifest、冲突和目标动作，零写入且不调用 MCP |

**对称卸载**（虽然不是 `/icode` 命令，但同样属于本步骤的核心操作）：

```bash
./mcp/uninstall.sh                     # 一键卸载当前默认 MCP（默认只清 Claude Code）
./mcp/uninstall.sh <name>              # 只卸载指定 mcp
./mcp/uninstall.sh --client codex      # 卸载 + 同时清 Codex 注册
./mcp/uninstall.sh --client codebuddy  # 卸载 + 同时清 CodeBuddy 注册
./mcp/uninstall.sh --client workbuddy  # 卸载 + 同时清 WorkBuddy 注册
./mcp/uninstall.sh --client all        # Claude Code + Codex + CodeBuddy + WorkBuddy 对称清理
```

## 执行步骤

1. **思考分级**（本步骤为 **L0：确定性执行**，不强制思考；见 [references/mcp_per_step.md](../references/mcp_per_step.md)「通用前置·分级思考」段）。作用域明确：执行确定性的 manifest 校验、文件发布、冲突检查和 MCP 注册，不创建工单。
2. **参数翻译后运行根安装器**：公开 `--basic` 映射为内部 `install.sh --skip-mcp`，公开 `--preview` 映射为内部 `install.sh --dry-run`；最终命令为 `bash <工程根>/install.sh [<mcp-name>] [--client claude|codex|codebuddy|workbuddy|all] [--skip-mcp] [--dry-run]`。`--client` 默认 `claude`；仅显式 `codex`/`all` 才写 Codex skills 根；`codebuddy` 写共享的 Claude skills 根和独立命令桥；`workbuddy` 写独立 WorkBuddy skills 根和独立命令桥。内部参数不是 `/icode` 的公开别名。
3. 根 `install.sh` 会：
   - 先调用 `scripts/sync-to-global.sh` 安装 ICODE 本体；源码恰好位于目标 ICODE 目录时安全跳过自同步
   - 读取 manifest，把模板入口发布成各宿主技能根顶层的 `<skill-name>/SKILL.md`
   - 通过 `.icode-skill-owner.json` 区分受管技能；同内容旧副本可接管，不同内容的未托管同名技能会在任何写入前拒绝
   - 对 CodeBuddy 从仓库版本化模板发布 `~/.codebuddy/commands/icode.md`；同内容可接管，不同内容的未托管命令在任何 Skill 写入前拒绝，普通同步不修改 `mcp.json`
   - 安装后校验发布 hash，并确保 ICODE 内没有可发现的嵌套技能入口
4. 未指定公开 `--basic`（即内部未传 `--skip-mcp`）时，根安装器再调用已安装 ICODE 内的 `mcp/install.sh`；该脚本会：
   - 按 `mcp/servers.json` 的九项发行清单选择入口；旧版本无清单时兼容扫描 `mcp/*/install.sh`。保留的五个业务兼容目录不再次进入默认安装
   - 逐个 `bash <子工程>/install.sh`，每个子工程 install.sh 自带：
     - 环境探测（Python/Node/npx/uv 等）
     - **缺啥补啥**（如 vision-bridge 建 venv；npm 类懒加载）
     - 经共享模块 `mcp/_lib/claude_registry.py` 导出 entry 到 `~/.claude/icode_data/mcp_entries/<name>.json`；只有选择 Claude 或 all 时才写 `~/.claude.json`，显式其他宿主仅导出，不改未选 Claude 的注册与回执
   - 失败项不阻塞后续；最终汇总成功/失败计数
   - **`--client codex|all` 时**：每个子工程成功后再 `python3 mcp/_lib/client_registry.py codex-register <name>`（读导出的 entry → `codex mcp add <name> [--env K=V ...] -- <cmd> [args]`，add 后回读 inspect 确认）。Codex 注册失败计入失败清单，不阻塞其他子工程
   - **显式 `--client codebuddy`，或 `all` 且检测到 CodeBuddy 时**：把同一 entry 合并到 `~/.codebuddy/mcp.json`；同名不一致、损坏 JSON 均失败关闭，不静默覆盖
   - **显式 `--client workbuddy`，或 `all` 且检测到 WorkBuddy 时**：把同一 entry 合并到 `~/.workbuddy/mcp.json`；失败关闭策略与 CodeBuddy 相同
5. **汇总结果**：任一阶段失败都返回非零，不能把“技能成功、MCP 失败”汇总成全量成功；按冲突或依赖提示处理后重跑
6. **必读提示**（按客户端区分）：
   - Claude Code：重启 Claude Code 后注册生效
   - Codex：新建或重开 Codex 任务后生效（当前任务不会热加载新 MCP）
   - CodeBuddy：新建或重开 CodeBuddy 会话后生效
   - WorkBuddy：新建或重开 WorkBuddy 会话后生效

## 密钥约束（首要边界）

- 本步骤**不接触任何 KEY**：vision-bridge 等需要 KEY 的 MCP，**只引导 `config.json` 模板**，不读取、不修改、不上传任何 KEY
- 任何 mcp 的 KEY（如 vision-bridge 的 base_url/api_key/model）**由用户自行设置环境变量**，由 install.sh 写到 `~/.claude.json` 的 `env` 段（**仅写路径占位，不写真值**）
- 普通网页邮件分析不要求配置 `icode-mail-observe`。只有用户选择无人值守/邮箱范围 IMAP 时，密码或授权码才由用户自行设置为 `ICODE_MAIL_OBSERVE_SECRET`，或放入配置指向且权限为 `0600` 的 `credential_file`；安装器只注册配置路径，不读取、不复制、不回显凭据
- 严格按子工程 `install.sh` 的设计边界执行，不绕开子工程的探测逻辑

## 异常处理

- **子工程 install.sh 失败**（非零退出）：脚本不中断后续子工程，继续跑后续；最终汇总里显示失败项
- **共享技能同名冲突**：目标无 ICODE 所有权标记且内容与源不一致 → 整体预检失败；安装器不自动覆盖或删除，先人工改名/移走再重跑
- **Codex 注册失败**（`--client codex|all` 时）：Codex 已有同名且内容不一致（add 未覆盖）→ 提示先 `codex mcp remove <name>` 再重试；entry 未导出 → 提示先跑子工程 install。均计入失败清单，不自动 remove（避免破坏性更新）
- **CodeBuddy 命令/MCP 冲突**：未托管的 `~/.codebuddy/commands/icode.md` 与模板不同 → 在任何 Skill 写入前拒绝；`mcpServers.<name>` 内容不一致或 `mcp.json` 损坏 → 保留原文件并返回非零，不自动覆盖
- **WorkBuddy 命令/MCP 冲突**：未托管的 `~/.workbuddy/commands/icode.md` 与模板不同 → 在任何 Skill 写入前拒绝；`~/.workbuddy/mcp.json` 中 `mcpServers.<name>` 内容不一致或 JSON 损坏 → 保留原文件并返回非零，不自动覆盖
- **环境探测失败**（如 Node.js / uv 未装）：install.sh 会**主动尝试安装**（按平台优先级：brew / curl / winget / powershell），失败再给手动步骤
- **`mcp/` 下无子工程**：脚本提示"未找到 * /install.sh"，退出 0（非错误）
- **网络不可达**（如 pip/npm 源不可达）：共享技能已经安装时会明确报告 MCP 阶段失败；修复网络或依赖后重跑，可幂等更新
- **vision-bridge 的 config.json 三件套（base_url/api_key/model）未填**：install.sh 只生成模板，不阻断；mcpServer 启动时 UnconfiguredProvider 会回退提示

## 已知体验问题（2026-08 新增）

`/icode install` 一键装完后，**部分 MCP 启动行为可能影响首次体验**——提前说明便于排查：

- **cheap-research LLM 类工具装完需 KEY**（仅 `llm` capability 8 个必填 KEY）
  - **症状**：cheap-research 的 `llm` 类工具（summarize / extract / propose_repo_facts / diff_summary / fill_template / retrieve_similar / generate_filename / select_template）是便宜 LLM 推理，**未配 provider 时调用会 fallback 提示"未配置 platform"**；`local` 6 个 + `fetch` 1 个**不受影响照常可用**
  - **解决**：编辑 `~/.claude/skills/icode/mcp/cheap-research/config.json` 填三件套（`provider` / `base_url` / `api_key` / `model`），不绑任何平台
  - **降级**：未装或未配置 → 对应子任务 Agent(`model="haiku"`) 兜底（不报错不阻塞）；本地/网络类子任务不受 provider 配置影响

- **vision-bridge 未配置时 fallback 提示**
  - **症状**：vision-bridge 装完没填 config.json 时，工具调用返回 fallback 字符串，AI 不会自动处理图片/视频
  - **解决**：编辑 `~/.claude/skills/icode/mcp/vision-bridge/config.json` 填三件套
  - **降级**：按 `references/media_routing.md` 路由；仅宿主已证明多模态时走 native，否则降级 `text_only` 并记录视觉缺口

## 验收标准

- ✅ 根 `install.sh` 退出 0，所选宿主的 `icode/SKILL.md` 存在
- ✅ manifest 中全部共享技能位于技能根顶层，发布 hash 一致，且 `icode/skill-packs/` 内不存在嵌套 `SKILL.md`
- ✅ 每个共享技能所有权标记合法；不同内容的未托管同名目录没有被改写
- ✅ 未跳过 MCP 时，`mcp/install.sh` 退出 0（单个 MCP 失败不阻塞其他，但最终汇总返回失败）
- ✅ `~/.claude.json` 的 `mcpServers` 包含所有声明的、依赖满足的 MCP
- ✅ `--client codex|all` 时 `codex mcp list` 含对应 MCP（或已提示同名不一致需人工处理）
- ✅ `--client codebuddy` 时命令桥、所有权标记和 `mcpServers` 注册存在；重复执行内容幂等
- ✅ `--client workbuddy` 时 WorkBuddy 技能根、命令桥、所有权标记和 `~/.workbuddy/mcp.json` 注册存在；重复执行内容幂等
- ✅ user 提示已发布「重启 Claude Code 后生效」（Codex/CodeBuddy 分支另有「新建/重开生效」提示）
- ✅ 公开 `--preview`（内部 `--dry-run`）零写入；重复安装内容幂等；运行时配置未被镜像删除
- ✅ **未上传任何 KEY**：检查 `git diff` 仅含 markdown/bash/python，未含 api_key/token 字面量

## 跨平台 Node MCP 启动

默认 context7、memory、playwright、sequential-thinking 使用发行中固定版本及完整依赖锁，安装到用户私有受管运行时。npm 仅在安装/升级阶段执行；注册为绝对 `node` 路径加包声明的真实 CLI `.js`，日常启动不经过 npm/npx 或额外常驻代理。包、服务名和工具协议保持独立，默认服务总数仍为9。

重复安装先校验包及文件摘要；失败保留旧运行时和已存在注册，不能以缺失/损坏缓存冒充安装成功。受管包目录不放 memory 图谱，迁移必须保留原有效数据路径、各宿主环境变量及 CLI 参数。自定义实现默认保护；显式收编必须绑定具体宿主、服务和旧节点摘要，并备份原注册。

旧 memory 使用相对路径或包内默认图谱时，安装器必须证明原 CLI 的位置；不能确认宿主原启动目录、缓存或本地包来源时会停止迁移。可在确认旧图谱位置后，在该宿主旧注册中明确设置绝对 `MEMORY_FILE_PATH` 再重试；不要为了通过安装而指向空图谱。

Windows 可使用便携 Node；Python 探测验证真实执行结果并支持 `py -3`，不接受 WindowsApps 空入口。Linux/macOS 同样直接运行 Node CLI。显式使用其它 npm 实现时保留既有兼容安装路径，不能把未知包静默替换为默认固定版本。

**修改 MCP 后的步骤**：
1. 修改 `mcp/<name>/scripts/register_mcp.py` 或 `mcp/<name>/install.sh`
2. `bash mcp/<name>/install.sh`，先完成包和原配置预检，再更新受管条目；不需要先删除旧注册
3. **重启 Claude Code**（启动时同步加载 mcpServers，中途修改不生效）

## DOCX 自管运行时

`./install.sh` 在 ICODE 同步成功后，自动运行已安装副本的 `tools/docx/bootstrap_runtime.py`。它在 `~/.local/share/icode/runtime/docx/<lock-hash>/` 创建独立 venv 并安装锁定依赖，不使用全局 pip、sudo、宿主 `python-docx` 或系统 LibreOffice。首次安装需要包索引网络（离线发行可随 `tools/docx/wheels/` 附带 wheels）；失败时 ICODE 同步结果保持有效，但安装命令以非零退出，不能把 DOCX 能力宣传为可用。

根安装器随后自动运行 `tools/docx/bootstrap_renderer.py`：以发行源码的 `renderer_packages.lock.json` 固定官方 HTTPS 包、长度及 SHA-256，在用户 `~/.local/share/icode/runtime/docx-renderer/` 独立解包并原子登记；缓存/离线包也必须重校验。源码不携带本机绝对路径，不调用 sudo 或 Debian maintainer scripts。登记和运行时位于技能同步目录外，后续 `sync-to-global.sh` 不会覆盖。

当前渲染包支持 Linux x86_64、glibc≥2.35、kernel≥4.18、x86-64-v2 CPU，已验证 Ubuntu22.04；通用动态库、字体、dpkg-deb 与 ldd 仍需宿主具备。支持的平台遇到下载/哈希/解包/缺库/探针失败时安装返回非零，不伪报可用。不匹配的平台返回明确 unavailable，生成和结构验收仍可用，manifest 必须标注 `visual_qa_pending`。Windows/macOS/ARM 尚无 recipe。禁止回退系统 `soffice`。

`/icode docx` 默认渲染会复用同一安装器完成首次缺包补齐；显式 `--manifest` 只读该清单并禁用自动安装。`--check` 为零写入状态检查，`--offline --package-cache <目录>` 从固定名称且哈希符合 lock 的官方缓存安装。发行包生成器要求安装器、launcher、validator、lock 成套存在；发行验证流程 `docx-renderer.yml` 执行真实安装→同步→Word 页面渲染。

## 与其他步骤的关系

安装或升级结束后，按 [环境诊断与现场登记](../references/environment_diagnostics.md) 执行 `python3 tools/mcp_doctor.py --json`；从明确源码仓安装时附 `--source <源码根>` 检查核心安装摘要。列出注册漂移、外来平台路径、缺入口及待重载会话，不以脚本安装成功替代真实握手。该诊断默认只读；确认漂移属于 ICODE 受管条目后，可显式执行 `python3 tools/mcp_doctor.py --fix`（可加 `--only <name>`、`--probe`），它只按导出条目重定位 Node 路径并先备份，不改无关服务；`mcp/install.sh --check` 仍仅表示安装入口预检，不冒充运行期诊断。

- **与 `doc` / `docx` / `status` / `list` 并列**：均为独立步骤，不参与 1~6 流程推进
- **建议时机**：clone 仓库后立即跑一次；后续 install.sh 升级时再跑（增量更新）
- **不写工单**：不创建 `00_init.md` / `.ico_metadata.json`，不更新 `~/.claude/icode_data/index.json`

## 卸载时机

卸载当前默认 MCP 用 `mcp/uninstall.sh`（顶层脚本）。**注意**：
- 移除 `~/.claude.json` 注册项（经共享模块 `claude_registry.unregister`，同时清理 `~/.claude/icode_data/mcp_entries/<name>.json` 导出）
- `--client codex|all` 时同时 `codex mcp remove <name>`（未注册幂等跳过）
- `--client codebuddy|all` 时同时从 `~/.codebuddy/mcp.json` 移除对应节点，保留其他宿主设置和 MCP；损坏 JSON 失败关闭
- `--client workbuddy|all` 时同时从 `~/.workbuddy/mcp.json` 移除对应节点，保留其他宿主设置和 MCP；损坏 JSON 失败关闭
- WorkBuddy 安装到独立的 `~/.workbuddy/skills` 技能根；卸载技能本体需手动移除 `~/.workbuddy/skills/icode`（与 Claude/Codex 技能根处理一致，卸载脚本只清 MCP 注册）
- vision-bridge 默认不删安装目录与 `.venv`；要彻底清理安装 target 使用其 `uninstall.sh --purge`（源码仓不删）
- npm/uv 缓存系统级保留（不删，下次装仍可用）
## MCP 推荐

本步骤为 **L0（确定性执行，不强制思考）**（见 [references/mcp_per_step.md](../references/mcp_per_step.md)「通用前置·分级思考」段）：安装脚本 + 配置校验，无 LLM 分析子任务，不调用 sequential-thinking。除下述健康/策略复检外，其余 MCP 本步骤不调用。

统一 `icode-local` 的 `health_*` 与 `policy_*` 是本步骤的条件后端；旧宿主的 `icode-mcp-health` 与 `icode-mcp-policy` 继续兼容。安装完成后的新会话可做 manifest/入口及路由复检；当前安装进程仍以 shell 契约测试和 JSON/语法检查完成首次验收，不能反向依赖“刚注册但尚未热加载”的 MCP。

**强制约束**：🟢/🟢*/⚪ 语义 + 双保险机制（执行步骤内嵌 + thinking_core gate）详见 [SKILL.md「MCP 调用覆盖强制化」](../SKILL.md) + [references/mcp_per_step.md「双保险机制」](../references/mcp_per_step.md)；本步骤表内的 🟢/🟢* 标注按上方真源判定。
