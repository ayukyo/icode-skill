# 步骤 × MCP 推荐矩阵（强证据二元化）

> 默认本地 transport 为 `icode-local`：下表 `icode-workspace`、`icode-evidence`、`icode-local-index`、`icode-mcp-health`、`icode-mcp-policy` 是策略逻辑模块及兼容身份，实际调用分别使用 `workspace_`、`evidence_`、`index_`、`health_`、`policy_` 前缀。优先发现统一服务，旧宿主只暴露旧入口时继续兼容；两者均不可用再走声明的底层降级。模块触发条件及读写权限不因合并改变。

> 每个 icode 步骤推荐使用的 MCP。推荐级别二元化，消除 🟡"应该调"模糊地带：🟢 必须调（强证据场景满足）/ ⚪ 不必调（不评估）。详见 [mcp_integration.md](mcp_integration.md)。代码符号/引用/调用点检索统一走 grep/Read/git grep 文本层（见 [anti_laziness.md](anti_laziness.md) 第 21 条）。

审查范围、有效模式、条件轮次JSON、阶段Read/Dedup声明和v2门禁事实一致性按[审查证据合同](inspection_evidence.md)。工具履行不等于语义审查完成；缓存必须输入身份匹配，不因文件存在直接复用。

## 推荐级别语义

| 级别 | 符号 | 语义 | 触发条件 | 未调用的合规处理 |
|------|------|------|---------|-----------------|
| **必须调** | 🟢 | 强证据场景满足且工具在当前会话可调用时**必须调用**（先实际调用一次，失败/空才能降级） | 强证据场景满足（见下表），工具直接可见或通过宿主支持的发现接口取得 schema，且上层允许调用；配置不可读不能否定会话已暴露的工具 | **降级声明**：区分未暴露、策略禁止和实际调用失败，记录真实依据及替代结果；注册状态未知时不猜测 |
| **不必调** | ⚪ | 强证据场景不满足，**无需评估、无需声明** | 强证据场景不满足 | 无需说明 |

## 强证据场景判定

**判定时机**：每个步骤开始时（thinking_core gate + 执行步骤内嵌点），按以下场景判定每个 MCP 是否 🟢。**不满足强证据场景 = ⚪ = 不评估不声明**。

| MCP | 🟢 强证据场景（满足即必调） | ⚪ 否则 |
|-----|---------------------------|--------|
| **sequential-thinking** | L2/L3 复杂推理/高风险对抗步骤（按 [thinking_core.md](thinking_core.md)「分级思考（reasoning gate）规则」分级；默认 L2：plan/review/code/patch/log/deepcheck/audit；升 L3 时另加对抗） | L0/L1（不进入可用性探测） |
| **context7** | init/plan/code 步骤 **且** 需求或代码涉及第三方库（package.json/Cargo.toml/go.mod/requirements.txt/pom.xml/build.gradle 等声明依赖，且需求触及该库 API） | 其余步骤 / 不涉及第三方库 |
| **vision-bridge** | 任意步骤存在图片/视频/PDF 视觉区域，**且** [media_routing.md](media_routing.md) 选择 `bridge`/`dual`（纯文本或能力未知 session、高风险独立复核等）；TB/本地视频先抽关键帧，密集页按 tile | 路由选择 native → 保留 session 原生视觉；bridge 不可用且 native 未证明 → `text_only` + 视觉缺口；未知能力禁止试探性注图 |
| **playwright** | deepcheck/audit 步骤 **且** 前端工程（含 .html/.jsx/.tsx/.vue 或 package.json 含 react/vue） | CLI/后端/嵌入式工程 |
| **memory** | init/plan 步骤 **且** 本工程历史工单数 ≥ 1（`~/.claude/icode_data/index.json` 中本 project_path 工单数 ≥ 1） | 新工程首个工单 / demo |
| **cheap-research** | log/doc/review/deepcheck/audit/patch 步骤 **且** 命中正文有执行点的候选子任务（TB 评论预提取 / 远程 README 拉取 / dedup 分类找重复 / 审查输出压缩 / Fixed 预扫 / 仓库事实候选 / 差异摘要 / patch 各阶段映射），**或** merge 步骤 **且** 多轮 review（跨轮 issue 合并汇总 summarize，见 [steps/03_merge.md](../steps/03_merge.md)「合并定稿」段；N=1 轮时跳过）——**实际以 [tools_manifest.json](../mcp/cheap-research/tools_manifest.json) 与各步骤正文执行点为真源，推荐表不与正文矛盾**（init/plan/code/status/readme/docx 正文无 cheap-research 调用执行点：历史检索/ADR 检索/现状盘点/文件名/模板选择均走确定性机制 Read/rg/规则，`--scan` 零 LLM 信号词匹配，标 ⚪） | **不接管决策**：3 质疑者对抗 / 架构决策 / 终审裁决 / 修复方案 / 用户对话一律不走；推理敏感度中等的"灰区"也不走（零灰区原则）；install/list/bak 无入选子任务 |
| **ICODE 本地 MCP 套件** | 先查 [`mcp/icode-mcp-policy/policy.json`](../mcp/icode-mcp-policy/policy.json) 对应 step；route 的 condition 成立且服务在当前宿主可调用时使用。`required=true` 表示条件成立后必须先实际调用，失败才能降级 | 未命中 condition 时不调用；缺失时先确认 adapter（fastmcp/node 可用则不降级）；两者都不可用时使用同一安装目录的同步 CLI（见「降级路径」），再回退当前确定性工具链并声明降级。`icode-mcp-health` 仅 install/CI，`icode-local-index` 仅大语料或已有索引，`icode-device-observe` 仅真机/fixture 观测；普通显式网页邮件链接使用已登录浏览器，`icode-mail-observe` 仅用于无人值守、邮箱范围搜索或用户显式选择 IMAP |

### ICODE 本地 MCP 步骤路由（摘要）

| 服务 | 主要步骤 | 降级 |
|---|---|---|
| `icode-evidence` | log/doc/deepcheck/audit/patch/verify；plan/review/readme/ppt/docx 按证据条件 | `tools/evidence_intake.py` + Read/rg/hash |
| `icode-workspace` | plan/code/merge/deepcheck/audit/worktree/verify | git/compile_commands/file/readelf/nm |
| `icode-device-observe` | log/patch/verify；audit 只消费 | 现有设备脚本/ssh/adb，只读且显式记录命令 |
| `icode-mcp-health` | install、MCP 升级复检、CI | shell 契约测试 + Inspector 手工复检 |
| `icode-mcp-policy` | 新本地 MCP 调用前、install | 直接读取 policy.json；无策略则拒绝新增 MCP 调用 |
| `icode-local-index` | init/log/plan/code/deepcheck/doc/docx/learn/list 的大语料或已有索引 | `rg`；索引 stale 时先回读原文或重建 |
| `icode-mail-observe` | 仅无人值守、邮箱范围搜索或用户显式选择 IMAP；普通显式网页链接不触发 | 已登录网页邮箱优先，或 `tools/email_intake.py` 解析 `.eml/.msg`；保持缺失线程/附件为 gap |

完整 condition、required 和 tool/operation allowlist 只维护在 `policy.json`，本文不复制全部规则。

邮件正文、地址、HTML、表格、图片、附件、日志及派生摘要默认不得进入 `cheap-research` 的远程 `llm`/`fetch` 能力；其确定性 `local` 工具只可处理授权证据根内的数据。只研究与邮件内容分离的公开主题不受此限制；外发邮件派生内容必须另有明确 provider 与披露范围授权。

**判定执行**：

- context7 的"第三方库"探测：步骤 1 plan 开始时 `ls` 顶层 + grep 依赖文件，结果写入 `01_plan.md` §1.5；log 步骤开始时同样探测，结果写入 `log_analysis.md §2.0`
- memory 的工单数探测：Read `~/.claude/icode_data/index.json` 按本工程 project_path 计数
- vision-bridge/playwright 的工程类型/媒体探测：按会话上下文 + 工程文件判定

## 并发禁区（防 AI 在不该并发时强制并发）

> **背景**：Claude Code 引擎对**互相独立的 IO 工具调用**（多 Read / 多 Bash）**自动批处理并行**——文档**无需也不应**写"请并发"（写了反而会误导 AI 在不该并发时触发并发）。以下是 3 类**必须禁止**并发的硬边界：

| # | 禁区 | 反例 | 正确做法 |
|---|------|------|---------|
| 1 | **同一产物文件并发写** | 06_audit.md §6.7 三视角（A/B/C）写同一段 → 并发 3 spawn 同时改 §6.7 段内容 | **独立收集 facts**（仅 Read / 检索 / 评估，不写产物）→ **主代理顺序调和落地**；等待按 [subagent_spawn_wait.md](subagent_spawn_wait.md) 使用宿主支持的有界等待与墙钟截止。 |
| 2 | **数据有依赖的后置调** | `retrieve_similar(query=从 summarize 提炼的症状, candidates=索引)` 依赖 `summarize(产物)` 的输出 → 把两者并发 | **串行**：先等 `summarize` 摘要出来，**再**触发 `retrieve_similar` |
| 3 | **无可授权的 spawn / MCP 能力时** | 未核对宿主能力和授权就调用子代理或 MCP | 按 [adversarial.md](adversarial.md) 区分未暴露、禁止、容量不足和失败；主代理事实复核须标注，不能冒充独立裁决。MCP gate 保留真实 eligibility 和不可用依据。 |

**反之允许并发**（**不写文档，引擎自动批处理**）：
- 阶段内多个**独立 Read 文件**（无依赖关系）——引擎自动并行
- 阶段内多个**独立 Bash grep/scan/trace**（无依赖、无同文件写入）——引擎自动并行
- 多个 cheap-research 工具调用（`summarize(A)` + `summarize(B)` 互相独立）——引擎自动并行

**为什么不写"请并发"具体场景**：写"阶段 N 用 X 个并发调用"是过度指令——(1) AI 引擎已自动做，(2) 写法会误导 AI 在不该并发时（如禁区 #1）触发并发，(3) 实际节省在 IO 比例较低的步骤可忽略。

## 通用前置（分级思考 reasoning gate）

> **强制思考不再以「每步必调 sequential-thinking ≥3 次」承载**，改为 **reasoning gate 分级（L0～L3）** 选择思考载体：
>
> - **L0 确定性执行**（status/list/help/install/bak/learn）：不调用 sequential-thinking，只执行机器门禁（`mechanism=deterministic_checks`）。
> - **L1 简短决策**（readme/ppt/docx/study/close/reopen/worktree/init/doc/limit/merge）：写决策摘要（study 写库外私有溯源；工单步骤写 `.decision_anchors.json`），不调用 sequential-thinking。
> - **L2 复杂推理**（plan/review/code/patch/log/deepcheck/audit）：**必须调用** sequential-thinking 3～5 步（`mechanism=sequential-thinking`），不可用时结构化降级。
> - **L3 高风险对抗**（任意步骤命中升级触发器）：L2 + 独立对抗验证（`mechanism=sequential-thinking+adversarial`）。
>
> 默认等级表 + 升级触发器唯一真源 = `mcp/reasoning-gate/gates.json`（本文件只作索引，不重复定义常量）。分级/触发原因写入 `{ICODE_OUT_DIR}/.thinking_gate_trace.jsonl`，校验器 `python3 tools/lint_thinking_gate.py` 在步骤转换前强制校验。完整流程见 [thinking_core.md](thinking_core.md)「reasoning gate 执行门（gate）流程」段。
>
> **默认等级表（速查）**：
>
> | 命令/步骤 | 默认等级 | 说明 |
> |---|---|---|
> | help / status / list | L0 | 纯查询和格式化，依赖 schema/索引校验 |
> | install / bak | L0 | 依赖检测、路径校验、原子写和回读 |
> | learn | L0 | 项目内只读观测分类；不在本步骤执行 Skill 晋升或发布 |
> | study | L1 | 选题、卷章复用与公开边界；摘要保存在库外私有溯源 |
> | readme / ppt / docx | L1 | 交付内容取舍，通常不涉及新根因裁决 |
> | close / reopen / worktree | L1 | submission guard + 不可逆操作确认；多仓歧义升级 |
> | init / doc / limit | L1 | 汇总需求和规则；范围冲突或多方案时升级 |
> | merge | L1 | 审查结论一致时直接合并；冲突意见升级 L2 |
> | plan / review / code / patch | L2 | 方案、调用链或实施风险 |
> | log / deepcheck / audit | L2 | 根因候选、反证和完整性判断 |
> | 任意架构级/高风险场景 | L3 | 与当前步骤名称无关，触发即升级 |
>
> **升级触发器索引**：升 L2 = `multiple_candidates` / `multi_module_multi_file` / `concurrency_state_machine` / `evidence_conflict` / `deviation_escalation` / `unverified_key_assumption` / `shared_interface_change`；升 L3 = `destructive_irreversible` / `new_global_gate` / `conflicting_high_confidence` / `conclusion_repeatedly_overturned` / `external_evidence_conflict`。语义见 [thinking_core.md](thinking_core.md)「分级思考（reasoning gate）规则」。`fast` 不固定降级思考等级——只减少 review/deepcheck 流程轮次，命中 L2/L3 触发器仍按对应等级执行。
>
> **L2/L3 的 sequential-thinking 可用性判定与降级**：见 [thinking_core.md](thinking_core.md)「判定 MCP 是否可用」；L0/L1 **不进入**该探测。

## 推荐矩阵

> 矩阵标**除 sequential-thinking 外的**MCP 默认推荐；sequential-thinking 只对 L2/L3 生效（见上方「通用前置」）。实际执行按上方「强证据场景判定」动态判定。强证据场景不满足时，即使下表标 🟢 也降为 ⚪。

| Step | context7 | vision-bridge | playwright | memory | **cheap-research** |
|---|---|---|---|---|---|
| **0 init** | 🟢* | 🟢* | ⚪ | 🟢* | ⚪ |
| **0 log** | 🟢* | 🟢* | ⚪ | 🟢* | 🟢* |
| **doc** | ⚪ | 🟢* | ⚪ | ⚪ | 🟢* |
| **docx** | ⚪ | ⚪ | ⚪ | ⚪ | ⚪ |
| **learn** | ⚪ | ⚪ | ⚪ | ⚪ | ⚪ |
| **study** | ⚪ | ⚪ | ⚪ | ⚪ | ⚪ |
| **1 plan** | 🟢* | 🟢* | ⚪ | 🟢* | ⚪ |
| **2 review** | ⚪ | 🟢* | ⚪ | ⚪ | 🟢* |
| **3 merge** | ⚪ | ⚪ | ⚪ | ⚪ | 🟢* |
| **4 code** | 🟢* | 🟢* | ⚪ | ⚪ | ⚪ |
| **5 deepcheck** | ⚪ | 🟢* | 🟢* | ⚪ | 🟢* |
| **6 audit** | ⚪ | 🟢* | 🟢* | ⚪ | 🟢* |
| **7 readme** | ⚪ | 🟢* | ⚪ | ⚪ | ⚪ |
| **patch**| 🟢* | 🟢* | 🟢* | 🟢* | 🟢* |
| **install/list/bak** | ⚪ | ⚪ | ⚪ | ⚪ | ⚪ |
| **status** | ⚪ | ⚪ | ⚪ | ⚪ | ⚪ |

`🟢*` = 默认 🟢，但实际需满足强证据场景才必调（不满足降为 ⚪，无需声明）。

## 详细说明（强证据场景下的用途）

### 0 init（需求初稿对话）
- **context7**：库调研（"用 React 19 还是 18？"）——仅需求涉及第三方库时
- **vision-bridge**：识别用户给的设计图/截图——仅用户给图时
- **memory**：read_graph 查跨工单偏好——仅本工程有历史工单时


- **cheap-research**（⚪）：本步骤正文**无 cheap-research 调用执行点**——现状盘点走主会话 Read/rg（步骤 4「了解现有工程」），历史工单检索走确定性 Read `~/.claude/icode_data/index.json`（源1·历史工单检索）+ 定点读原文（见 [steps/00_init.md](../steps/00_init.md) 步骤 2）。`retrieve_similar`（确定性预筛后对历史候选排序）/ `summarize`（工程结构长文压缩索引）可作**可选增强**，非强证据场景不评估。**不接管决策**：需求点抽取 / 4 维度验证清单 / 链路图绘制走主会话（推理敏感）
### 0 log（日志根因分析）
- **context7**：库 API 行为查证——仅涉及第三方库行为时
- **vision-bridge**：TB/本地日志含媒体时先按 [media_routing.md](media_routing.md) 判定。selected mode 为 bridge/dual 才调用；native 保留宿主强多模态；text_only 记录附件清单、关键帧和视觉缺口。视频先抽帧，所有分析结果绑定 hash/模型/提示/页或裁剪来源。

- **cheap-research**（🟢*）：**阶段2 TB 评论预提取**（`extract`，评论 ≥ `tb_comment_extract_min`（gates.json 常量）时批量预提取要点，主会话回读高价值评论原文；详见 [steps/log.md](../steps/log.md)「TB 评论预提取」段）。**TB 缺陷源拉取走 `tb_pull.py`（非 fetch_remote）**；长上下文压缩（阶段 0/1/2）/ 8.6 memory 沉淀无正文执行点，可作可选增强。**不接管决策**：阶段 3 链路图分析 / 阶段 4 根因假设 / 阶段 6+7 对抗分析 / 阶段 8 修复建议 / 追问机制一律不走（高风险子任务）

### doc（工程知识库生成）
- **vision-bridge**：截图分析——仅用户给图时
- **cheap-research**（🟢*）：仓库事实候选（`propose_repo_facts`，输出 candidate 须实证）+ 章节模板填充（`fill_template`）+ 进度输出（`fill_template`）+ 6 级模块识别（`scan_modules`）+ 增量判定（`scan_patterns`/`diff_summary`）+ 远程依赖 README 拉取（`fetch_remote` 拉模块仓库 README 作为模块文档参考输入）。**不接管决策**：意图识别走主会话（推理敏感度中等），把控"该写哪章"的决策

### docx（Word 交付）
- **reasoning gate**：L1。记录 P0/P1 路由、来源、输出位置与视觉验收状态；不调用 sequential-thinking。
- **ICODE 本地 MCP**：P0 单 Markdown 不调用。P1 引用工单、知识库、日志、附件或外部文档时按 `policy.json` 尝试 `icode-evidence` 做 hash 回指；大语料才用 `icode-local-index` 找候选，命中仍须 Read/rg 回读原文。
- **其它 MCP**：均为 ⚪。DOCX 生成、OOXML 结构验收及 renderer ABI 选择均为 ICODE 自管本地工具，不新增 DOCX MCP，也不使用 PATH 的 LibreOffice。

### 1 plan（拟定计划）
- **context7**：库 API 核对——仅涉及第三方库时
- **vision-bridge**：识别截图——仅用户给图时
- **memory**：read_graph 查跨工单记忆——仅有历史工单时


- **cheap-research**（⚪）：本步骤正文**无 cheap-research 调用执行点**——历史 ADR 检索走确定性 Read `~/.claude/icode_data/index.json` 定点读（按 verdict 分流，见 [steps/01_plan.md](../steps/01_plan.md) 步骤 2「历史参考」）。`propose_repo_facts`（仓库事实候选，须实证）/ `retrieve_similar`（历史 ADR 候选排序）/ `validate_migration_ops`（迁移 ops 校验）可作**可选增强**，非强证据场景不评估。**不接管决策**：4 维度设计态固化 / 风险评估 / 接口误用预审 / 端到端路径推演走主会话（推理敏感/中风险灰区不做）
### 2 review（审查）
- **vision-bridge**：截图分析——仅用户给图时


- **cheap-research**（🟢*）：dedup 分类/找重复（`extract`，见 §2.5.7）+ 审查输出压缩（`summarize` 压缩审查结果供 merge 消费，见 [steps/02_review.md](../steps/02_review.md) 步骤 6）。其余（`diff_summary` 增量审查 / `fill_template` 维度结果 / `retrieve_similar` 历史 issue / `scan_patterns` / `trace_refs`）可作可选增强，非强证据场景不评估。**不接管决策**：3 质疑者对抗验证 / 审查意见合成走主会话（高风险）
- **dedup 子阶段**：见 §2.5.7。**强证据** = cheap-research 🟢 + 函数数 ≥ `dedup_min_functions`（gates.json 常量）→ ripgrep 抽函数（catalog.json）+ `mcp__cheap-research__extract`（haiku 分类 + 高质量模型找 top 5 重复）。**降级**：函数数 < 阈值 → not-eligible；达到阈值时工具不可用也保持 eligible，按 unavailable_before_call 或 degraded_after_attempt 留痕，并可依[审查证据合同](inspection_evidence.md)真实执行人工等价去重；未能完成则声明未观测边界并保留去重债务，不伪造去重完成。工具资格 trace 以机器 catalog 为准，不将人工工作记为 MCP 调用。

### 3 merge（合并审查意见）
- **reasoning gate**：默认 L1（决策记录：逐条甄别审查意见 → 判断采纳/驳回 → 规划修改策略，写入 `.decision_anchors.json`）；存在冲突意见或跨模块歧义时升级 L2/L3
- **cheap-research**（🟢*）：跨轮 review 汇总（`summarize` 压合并后的 issue JSON 到 ≤1K token，见 [steps/03_merge.md](../steps/03_merge.md)「合并定稿」段）——**仅多轮 review（>1 轮）时**，N=1 轮跳过；主代理看 merged_summary 决定采纳/驳回，**细节仍以逐 JSON 细读为准**，不替代回读原文。**不接管决策**：采纳/驳回/分流决定走主会话

### 4 code（编码）
- **context7**：实时查库 API——仅涉及第三方库时
- **vision-bridge**：截图分析——仅用户给图时


- **cheap-research**（⚪）：本步骤正文**无 cheap-research 调用执行点**（编码/编译/测试/复检全走主会话 + 文本层）。`validate_migration_ops` 可作**可选增强**（调用者给出 schema ops 时的路径安全校验与规范化，不发现差异、不决定迁移什么，主会话审核后手动执行）。**不接管决策**：关键设计 / 编码实施 / Code Review Fix 4 维度复检走主会话（推理敏感）。死代码清理 / 批量补全 / 格式化不入选（价值 < 3 ★）
### 5 deepcheck（复检）
- **playwright**：跑 E2E——仅前端工程时
- **vision-bridge**：截图分析——仅用户给图时


- **cheap-research**（🟢*）：Fixed 预扫（`scan_patterns` 功能点×代码位置机械预扫，见 [steps/05_deepcheck.md](../steps/05_deepcheck.md) 步骤 5）+ dedup（`extract`，见 §9.4）。`diff_summary`（Reverse 阶段对比）/ `summarize`（阶段摘要压缩）可作可选增强，非强证据场景不评估。**不接管决策**：Fixed/Free 阶段 / 3 质疑者对抗（A6）走主会话（高风险）
- **dedup 子阶段**：见 §9.4。**强证据** = cheap-research 🟢 + 声明review_scope内函数数 ≥ `dedup_min_functions`（gates.json 常量）→ 范围内完整dedup（5 阶段：抽取→分类→拆分→高质量模型逐类找重复→报告）。**降级**：函数数 < 阈值 → not-eligible；进入 full Dedup 且函数数达阈值时，工具不可用也保持 eligible，按 unavailable_before_call 或 degraded_after_attempt 留痕，并可依[审查证据合同](inspection_evidence.md)真实执行人工等价去重；未完成须声明未观测边界，不伪造去重完成。**复用**：检测 `categorized.json` 是否已由 §2 02_review 生成且scope/tool/参数/源码hash身份匹配 → 复用避免重跑分类（中间产物路径 `{ICODE_OUT_DIR}/<ticket>/dedup/{catalog,categorized,duplicates/*.json}`，与 mcp_integration 一致）

### 6 audit（终审）
- **playwright**：真实 UI 验证——仅前端工程时
- **vision-bridge**：UI 截图分析——仅用户给图时


- **cheap-research**（🟢*）：仓库事实候选预审（`propose_repo_facts`，输出 candidate 须实证，见 [steps/06_audit.md](../steps/06_audit.md) 步骤 6 前）+ 计划vs代码差异摘要（`diff_summary`，步骤 7）。`fill_template`（6.4 交付报告提示 / 实现偏差备忘）/ `summarize`（schema 状态汇总）可作可选增强，非强证据场景不评估。**不接管决策**：6.1 终审报告裁决 / 6.2 强制修复 / 6.3 最终交付走主会话（高风险）
### 7 readme（交付报告）
- **vision-bridge**：附加 UI 截图——仅用户给图时


- **cheap-research**（⚪）：本步骤正文**无 cheap-research 调用执行点**——文件名生成与功能/查BUG 模板选择均为**确定性规则**（`project_path` basename + requirement 关键词小写下划线；`completed_steps` 含 `"log"` 判模板，见 [steps/07_readme.md](../steps/07_readme.md)「文件名生成」「智能模板选择」段），不调 LLM。模板填充/已知限制检索可作**可选增强**（`fill_template` 段落草稿 / `retrieve_similar` 查历史 BUG 防重复），非强证据场景不评估。**不接管决策**：风险章节提炼 / 内容定稿走主会话

### patch（追加修改）

> **全场景开放步骤**：patch 不预设任何 MCP 不适用——测试发现的问题可能涉及 UI 截图/视频证据、前端行为、第三方库、历史工单记忆等。reasoning gate 默认 L2（sequential-thinking），命中升级触发器升 L3；其余 MCP 全部 🟢*，**满足强证据场景才必调，不满足自动降 ⚪ 无需声明**。

- **context7**：涉及第三方库 API 时实时查库（同 code 规则）
- **vision-bridge**：用户测试发现问题带截图/视频证据 / TB 缺陷源附件含媒体时（同 log 附件规则）
- **playwright**：前端工程且补丁需浏览器行为验证时（同 deepcheck/audit 规则）
- **memory**：本工程历史工单数 ≥1 且新问题疑与历史工单/既有决策相关时（同 init/plan 规则）
- **cheap-research**（🟢*）：阶段1 现状摘要（`summarize` 压缩长产物/长日志）。**不接管决策**：增量计划 / 修改决策 / 复检结论走主会话（与 code 同级，推理敏感不走）

### install / list / bak
- **reasoning gate**：L0（install/bak 只执行机器门禁 + 写 trace；list 为纯查询，无 trace 要求），不调用 sequential-thinking，不需 cheap-research

### status
- **reasoning gate**：L0（纯查询；`--scan` 是**零 LLM** 信号词匹配；`--validate` 纯机器校验），不调用 sequential-thinking，无 trace 要求
- **cheap-research**（⚪）：本步骤正文**无 cheap-research 调用执行点**——`--scan` 是**零 LLM** 信号词匹配（`回退|不可行|证伪|废弃...` 粗筛 00_init 末轮/06_audit 结论段，见 [steps/status.md](../steps/status.md)「模式三」步骤 3），不调 `extract`；`--validate` 纯机器校验。**不接管决策**：verdict 标注走主会话（用户决策）

### learn
- **reasoning gate**：L0。只运行项目范围、确定性的观测分类与输出校验，不调用 sequential-thinking，也不写 thinking trace。
- **其它 MCP**：全部 ⚪。本步骤不联网补历史、不调用外部研究、不读取宿主私有会话；候选晋升另开正常 ICODE 工单后，才按对应步骤重新判定 MCP。

## 调用覆盖率强制化规则

1. **产物文件不记录 MCP 调用信息**：MCP 调用结果只进思考块「MCP 调用」段，不写入 01_plan.md / 02_review.md / 03_plan_final.md / 04_code_review_fix.md / 05_deepcheck.md / 06_audit.md / log_analysis.md / 00_init.md 等产物
2. **思考块每行**：MCP 名 + 实际调用结果（成功 / 降级 / 不适用）+ 证据
3. **可调用的 🟢 MCP 未实际调用**且无有效缓存 = 反偷懒第 21 条违规；工具未暴露必须有 unavailable_before_call 的发现与替代证据
4. **⚪ MCP 无需记录**（强证据场景不满足，不评估不声明）
5. **🟢 MCP 未在思考块留下调用/降级记录** = 反偷懒第 21 条违规（审计 grep 思考块核查）

> **cheap-research 例外（机器化 gate）**：cheap-research 的强证据执行点由**独立运行痕迹**承载，不进正式产物——
> - gate 真源：`mcp/cheap-research/gates.json`（阈值常量 + catalog 内全部 gate 的 eligibility condition）
> - 运行痕迹：`{ICODE_OUT_DIR}/.mcp_gate_trace.jsonl`（每 gate 一条最终判定，`decision` 词表 = `called` / `cache_hit` / `skipped_not_eligible` / `skipped_stage_not_reached` / `degraded_after_attempt` / `unavailable_before_call`）
> - 校验器：`python3 tools/lint_mcp_coverage.py <out_dir> [--step <step>] [--strict] [--json]`（step 转换前运行；eligible 未履行 gate 不得标流程合规）
> - 完整流程见 [thinking_core.md](thinking_core.md)「cheap-research 执行门（gate）流程」段

## 双保险机制

🟢 MCP 由两层强制驱动，确保真实触发（治本"只调某个必用项、其余 🟢 全跳过"问题）：

1. **执行步骤内嵌**（A 层）：cheap-research 等在各 step 执行步骤主体里有独立的调用指令（非末尾推荐表），AI 顺序执行必然走到——复制 L2/L3 sequential-thinking 的强制模式
2. **thinking_core MCP gate**（B 层）：L2/L3 思考前置流程里，思考块先列本步 🟢 MCP（工具直接可见且获授权则调用，不可见时仅使用宿主提供的发现接口）-> 实际调用 -> 结果进思考块。覆盖 context7/memory/vision-bridge/playwright

两层任一触发即合规。cheap-research 走 A 层（执行步骤内嵌）+ B 层，其余 🟢 MCP 走 B 层（thinking_core gate）。

**执行强制**：🟢 MCP 写进执行步骤主体和思考流程，AI 顺序执行必然真实调用。

## 降级路径

- **context7 不可用**：WebFetch 官方文档兜底，标降级
- **vision-bridge 不可用**：按 [media_routing.md](media_routing.md) 处理；宿主已证明多模态则 native，未证明则 text_only 并标视觉缺口，禁止猜测或试探性注图
- **playwright 不可用**：Bash + curl 兜底（无 JS 渲染），标降级
- **memory 不可用**：本对话手动笔记兜底，标降级
- **cheap-research 不可用**：主会话按原始证据兜底；只有宿主确实支持时才选用可用的低成本子代理，不绑定具体模型名。子代理按 [subagent_spawn_wait.md](subagent_spawn_wait.md) 使用宿主可执行的有界等待；未完成的必要证据保留债务。

- **ICODE 本地 MCP 套件不可用**：先区分未暴露、策略禁止、实际调用失败和 loopback 被拦。若 `mcp_doctor` 显示 `adapter=node`，`icode-local`、`cheap-research`、`icode-device-observe`、`icode-mail-observe` 的原生工具仍可用，不需要降级；`cheap-research` 的本地确定性工具可直接用，真正需要事件循环的 LLM/fetch 工具会返回 `requires_event_loop`，不得记为连接失败。仅当 fastmcp 与 node 都不可用时：`icode-local` 使用同一安装目录的同步 CLI（以 MCP 安装返回的 runtime_root 为基准）`<venv-python> mcp/icode-local/cli.py call <tool> --args-json '<json>'`；其余三个服务没有独立 CLI，按“工具不可用”记录。记录命令、参数摘要、退出码和输出摘要；gate 以 `degraded_after_attempt` 或 `unavailable_before_call` 留痕，不把 CLI 调用记为 MCP 调用。`health_probe_python_server` 需要事件循环，回环被拦时返回 `requires_event_loop`，不得记为成功。

**降级不是错误，但必须显式声明**：工具可调用时先实际尝试；工具未暴露时按 thinking_core 的 `unavailable_before_call` 记录发现依据、替代方法与结果引用，不伪造 attempted=true。
