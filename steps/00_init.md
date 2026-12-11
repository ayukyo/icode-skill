# 步骤 0 — 需求初稿对话（可选前置步骤）

**命令**: `/icode init [--debug] [<粗略需求>]` 或 `/icode init --guide [补充要求]`（`--debug` = 独立孪生不入索引；`--guide` = 从最近一次已完成的 init 分析派生新人指南）
**产出**: 常规模式 `{ICODE_OUT_DIR}/00_init.md`；`--guide` 模式 `{ICODE_OUT_DIR}/deliverables/guide.md` + `guide.audit.json`
**会话**: 主会话
**与后续步骤的关系**: **独立步骤，不自动串联到步骤1**。完成后用户须显式运行 `/icode start`（全流程）/ `/icode fast`（精简全流程）/ `/icode plan`（仅步骤1）才进入步骤1。复用规则详见 SKILL.md「调用命令」段的目录复用规则说明。

> **共享技能路由**：输入收敛前读取 [references/skill_routing.md](../references/skill_routing.md)，只加载命中当前需求证据的技能；邮件、线程或附件输入走 `email-evidence-intake`，宿主差异见 `host_adapters.md`。
> **工程接入门**：创建/复用工单前完整读取 [references/project_intake.md](../references/project_intake.md)，从用户路径解析实际工程根；唯一嵌套仓可自动进入，多根或扫描截断必须阻断，禁止在容器目录落 `.icode_output/`。

## 关键约定（必读）

- **常规 `/icode init` 即"新开一次需求初稿讨论"**：不带 `--guide` 时，每次调用都**创建一个全新的 `.icode_output/.icode_output_N/` 目录**，**不复用**之前任何 `init_in_progress` 状态的目录、**不续聊**之前的讨论。如果用户想继续上一次讨论，就直接对话，**不要再敲常规 `/icode init`**。
- **`/icode init --guide` 是显式派生覆盖**：它在任何新建逻辑之前分流，复用当前工作区最新且合格的 init 分析，刷新固定指南文件，**不创建新工单**、不把 `--guide` 当需求文字，也不推进主流程。
- **后续讨论由 AI 自主识别并增量更新**：`/icode init` 之后，用户在同一会话里继续提问/补充需求，AI 必须自主判断"这是对当前 `00_init.md` 的补充"，并按"后续每轮对话"流程处理（先 Read，再讨论，最后 Write 更新文档）。无需用户每轮都敲命令。
- **每轮都更新文档**：每轮对话结束前都必须 Write 一次 `00_init.md`，文档始终保持完整结构、内容到当前为止最新。

## 设计目标

为开放式需求讨论提供一个落档载体。允许用户跟 AI 多轮迭代讨论需求，**每轮对话后 AI 都增量更新 `00_init.md`**，文档始终保持"格式完整、内容到当前为止最新"的状态。用户随时停止，文档都可直接作为步骤1的输入。

## 执行步骤

### `--guide` 显式派生分支（优先于首次调用）

命令位置出现独立 token `--guide` 时，只执行本分支，完成后直接返回，**禁止继续执行下方“首次调用”新建流程**。

1. **参数边界**：`--guide` 不得与 `--debug` 或 `--worktree` 同时使用；组合出现时 L1 报错，提示移除冲突 flag 后重试。`--guide=true`、`-guide`、正文/代码块里的字样均不触发。其后的自然语言只作为读者、范围、篇幅、排除词和呈现方式约束，不写回原需求。
2. **锚定当前工作区和 skill 根**：先按 `project_intake.md` 得到实际工程根，再在该根执行 `WORKSPACE_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)`；把本次已读取 `SKILL.md` 所在绝对目录记为 `ICODE_SKILL_ROOT`。只允许从工作区根下的正常工单域选择，排除 `.debug/`、归档和其他工程。
3. **解析最新合格 init 工单**：

   ```bash
   python3 "${ICODE_SKILL_ROOT}/tools/icode_control.py" resolve-ticket --latest \
     --workspace "$WORKSPACE_ROOT" \
     --require-status init_in_progress \
     --require-artifact 00_init.md \
     --require-init-ready
   ```

   使用返回的绝对 `out_dir` 作为 `ICODE_OUT_DIR`。`--require-init-ready` 同时检查步骤 0 标记、7 个必需章节及各章实质内容；筛选发生在“取最新”之前，因此较新的 completed/空壳工单不能遮住较早但合格的 init 工单。没有合格项就 fail-closed，提示用户先运行并完成一次常规 `/icode init`；不得猜测目录或改用历史索引结果。
4. **保护原工单**：记录生成前的 `.ico_metadata.json`、`00_init.md` 与事件日志摘要。只允许创建/刷新 `deliverables/guide.md` 和 `deliverables/guide.audit.json`；不得修改 metadata、status、completed_steps、index、事件链、原始分析或其他主流程产物。
5. **加载完整契约**：必须完整 Read [references/guide_contract.md](../references/guide_contract.md)，再回读 `00_init.md` 所引用的当前源码、脚本、配置、测试和本地证据。来源不足的内容标为历史/建议/未验证，禁止脑补成现行流程。
6. **生成指南与证据账本**：正文固定写 `deliverables/guide.md`，内部事实/数字/工具审计固定写 `deliverables/guide.audit.json`。工具必须覆盖源码/安装路径、运行命令、工作目录、前置条件、配置、输出位置、覆盖/追加行为、硬编码限制与 static/runtime 验证等级；数字必须区分正式阈值、观测结果、缺陷率和工具默认值。
7. **执行两轮清洁审计**：第一轮查来源、数字和工具可执行性；第二轮查新人可读性、图文一致、端到端例子、事实/建议边界和内部信息泄漏。每轮发现问题先修正文与账本；禁止手写 `clean_rounds` 冒充通过。
8. **机器校验两次**：每轮修正后分别运行 `${ICODE_SKILL_ROOT}/tools/lint_guide_contract.py ... --record-round 1` 和 `--record-round 2`，由工具原子写入正文/账本 hash 回执；用户要求“不提 X”时两次都追加 `--forbid-term X`。任一次非零退出都继续修正，不能宣称完成。第二次通过后复核第 4 步三个原文件摘要未变化。
9. **交付**：用中文给出 `guide.md` 与 `guide.audit.json` 的绝对路径，说明“复用了哪个工单、未创建新工单、哪些结论仍待验证”。不要在面向新人的 `guide.md` 中写内部生成过程。

### 首次调用（即每次 `/icode init`）

1. **执行目录管理中的「创建新目录」逻辑**（**强制新建，不做任何复用判定**；含硬熔断，见真源），确定 `ICODE_OUT_DIR`。**`--debug` 时**：走「创建新目录」**debug 变体**（目录建在 `.icode_output/.debug/.icode_output_N`，N 与正常工单互不干扰，见 [references/dir_and_metadata.md](../references/dir_and_metadata.md)「创建新目录·debug 变体」），且 **debug 模式忽略 `--worktree`**（debug 需「同一 cwd 状态」作孪生对照，worktree 切换 checkout 违背该前提，见 [references/debug_mode.md](../references/debug_mode.md) §9）。**非 debug 时**：前置 worktree opt-in 判定（详见 [SKILL.md「目录管理·worktree 决策与创建」](../SKILL.md) + [references/worktree_isolation.md](../references/worktree_isolation.md) §1①）：
   - **判定两种触发形式之一**：A. flag 形式（消息命令位置的**独立 token** `--worktree`（双短横独立；不接受 `-worktree`/`--worktree=true` 等变体）） / B. 自然语言意图声明（"用 worktree 隔离做" 等显式措辞）；满足其一即触发 worktree 创建路径
   - **反向声明后置优先**：同一消息后置「别用 worktree」「不要 worktree 隔离」> 前置触发，取**最后一句**为最终意图
   - **必须做语境识别防误触**：仅正文叙述/反引号/代码块/文档片段中提及 ≠ 触发；模糊时**按未触发处理**（默认原地，靠 L1 触发回显暴露）
   - **触发回显 L1 强制 · 区分判定与执行态**（占位符 `<ticket-slug>` 动态回填实际值，**勿字面输出尖括号**）：
     - 判定·触发：`▶ worktree 隔离：即将启用 → 准备创建 ../<repo>-wt-<ticket-slug>/（分支 icode/<ticket-slug>）`
     - 判定·未触发：`▶ worktree 隔离：未启用（默认，原地建工单）`
     - 执行·成功：`▶ worktree 隔离：✓ 已创建 ../<repo>-wt-<ticket-slug>/（分支 icode/<ticket-slug>）`
     - 执行·失败：`▶ worktree 隔离：⚠ 创建失败，降级原地（wt_degraded=true，原因：<错误>）`
   - 触发 → 走 worktree 创建路径（创建**前**展示路径 + 分支名作为**告知非询问**；用户触发意图即一次性同意）；未触发 → 直接原地（默认行为，**不弹问**）
   - **违规阻止例外**：limit 「worktree 强制禁止」红线命中时（[steps/limit.md](../steps/limit.md) §7），AI 提示一次"本工程 limit 禁止 worktree，本工单回退原地建" + 回退原地（不创建 worktree）
   - AI **不得自创理由另行弹问** worktree（是否用 worktree = 用户消息意图决定，不由 AI 判断）
   - **目录仍为空时立即建立控制面出生记录**：生成非空 `ticket_id`，在写 `00_init.md`、trace、checkpoint 等任何产物前调用 `python3 tools/icode_control.py create --dir {ICODE_OUT_DIR} --ticket-id <id> --requirement '<原始需求>' --birth init|debug-init`。`create` 会拒绝非空目录和 normal/debug 域错配；不得拖到步骤 7 才创建，否则中断目录没有可验证身份。
   - **非 ASCII 需求（Windows 必读）**：`--requirement` 经 shell argv 传递时，Windows 可能按 ANSI 代码页解码，中文/emoji/长文本会乱码。需求含非 ASCII 时先把原文写入 UTF-8 文件，改用 `--requirement-file <path>`；`create` 成功后在步骤 7 回读 metadata `requirement` 与原文比对。发现乱码用 `metadata-update --set-json-file` 修复，**禁止手改 `.ico_metadata.json`**。`--requirement` 与 `--requirement-file` 只能二选一。
   - **debug 出生不建立候选合同**：`--birth debug-init|debug-log` 会跳过全仓候选快照（debug 不进入 code/patch），`--exclude` / `--candidate-limits-json` 对 debug 不适用并会被显式拒绝；这是控制面行为，不是错误。
   - **L0 环境快照（不阻塞）**：`create` 成功后运行 `python3 tools/mcp_doctor.py --json > {ICODE_OUT_DIR}/.environment_snapshot.json`（Windows 用 `py -3`；输出只含分类与计数，不含配置值）。出现 `foreign_os`/`stale_path`/`command_not_found` 时提示可显式运行 `tools/mcp_doctor.py --fix`（只修有导出条目的受管 server，写前备份）；本检查不阻断 init，也不把静态诊断当作真实握手。
2. **历史检索复用**（强制思考之前，全局索引存在时必须执行，详见 SKILL.md「历史检索复用」段）：
   - **`--debug` 分支（独立孪生对照 → 跳过源1·历史工单检索）**：debug 工单是**独立孪生**——它应**被参考**（产物供正常工单并列对照研读），**不去参考历史工单**。历史检索读 `index.json` 注入的是**历史正式工单**结论（debug 工单不入索引），参考它们会被既有结论带偏、无法独立形成自己的思考——正常工单与 debug 孪生两份对照收敛到同一历史结论，对照价值尽失。因此 debug 模式**整段跳过**下方源1·历史工单检索（两段式检索 / verdict 分流注入 / 重复模式检测），**保留**源2·段零工程文档检索 + limit 红线检查点。**跳过后在思考块「历史参考」标注**"debug 模式跳过历史工单检索（独立孪生对照），无历史工单参考，仅注入段零工程文档"（与 log.md 步骤4 debug 分支一致）
   - **源1·历史工单检索**（**debug 模式整段跳过，见上方 debug 分支**）：Read `~/.claude/icode_data/index.json`（不存在则跳过检索）
   - **两段式检索**：段一从本次粗略需求提炼关键词集，与各 ticket `keywords` 做 Jaccard 粗筛取 ≤10 候选（零 token，可复活预扫后排除剩余 stale）；段二只把候选 `keywords + requirement_points` 喂主代理精读打分选 top-N 命中（N 由梯度决定，明确无关则 0 条）。`/icode init` 每次强制新建目录，本次工单尚未入索引，故无需排除当前 ticket_id
   - **`/icode init` 注入分支**：命中工单只读其 `requirement_points`（需求要点清单，≤500 token/条），作为后续讨论的启发——提示用户"上次相似需求曾关注过这些点，本次是否也需要考虑"。**只进会话上下文，绝不写进 `00_init.md`**。
   - **结论级时效校验（防"历史需求要点被后续 commit 有意推翻"）**：注入前若发现"当前代码行为与某条历史工单需求要点冲突"（如历史工单要求新增的行为已被后续 commit 回滚/替代），对该工单执行 [references/project_docs_retrieval.md](../references/project_docs_retrieval.md)「过时校验」第 5 步（git 演进史判定）；判定"有意设计演进"→ 该条需求要点降级为"历史快照"，注入附 ⚠️ 警告「该要点已被 commit `<hash>` 演进/回退，当前行为以最新代码为准」，不作当前需求讨论基准。与「证据权威优先级」硬规则联动（[SKILL.md](../SKILL.md) 历史检索复用段）
   - **段零·工程文档检索**（与历史检索并行，候选合并排序；本入口检索时机：建目录后）：完整流程以 [references/project_docs_retrieval.md](../references/project_docs_retrieval.md)「段零·工程文档检索」+「module_docs 工程模块库」段为准（含步骤 1-5 + 3.5 反查父项目 + 3.6 关联工程检索 + 3.6 源码路径定位 [project_path+manifest+兜底]），**执行前必须 Read 该段全文（含顶部「段零步骤速查」导航），不得凭本行摘要执行**；stale 降级 / commit 校验 / 注入防重复等细节同该段
   - **注入防重复**（两源共用 `_inject_cache.json`）：无缓存则创建 `{"ticket_id":"<本工单非空 ID>","injections":[]}`，ticket_id 只从已由 `create` 建立的 metadata 读取；无 metadata 的 legacy 目录不新建缓存。注入前按 `(source, ref_id, slice)` 查缓存去重，已注入的跳过。历史源 slice=`requirement_points`；段零 slice=`section:<file>`。详见 [references/project_docs_retrieval.md](../references/ticket_storage_details.md)「注入缓存机制」段
   - **段零只读当前分支子目录是反交叉污染设计，不要误读为"被覆盖"**：详见 [steps/doc.md](doc.md) 顶部「⚠️ 多分支设计·反偷懒强约束」段（`project_docs_retrieval.md`「段零·工程文档检索」段），跨分支不交叉读是为防止跨分支借鉴失真；用户反馈"看不到其他分支文档"时**默认不是 bug**，应先 `ls project_docs/<id>/` 看是否有多分支子目录再判
   - 零命中不注入，不强凑参考
3. 处理输入参数（**两种都支持**，本步骤只**构思内容框架**，实际 Write 在步骤6；深度读代码在步骤4）：
   - **有参数**（`/icode init <粗略需求>`）：将参数作为初始需求，结合步骤2历史参考（若有），**构思**第一版 `00_init.md` 各章节内容框架（此时不深入读代码，代码细节留给步骤4）
   - **无参数**（`/icode init`）：**构思**空模板版 `00_init.md`（各章节内容写"待补"），然后主动询问用户"这次想做什么？"开启对话
4. **了解现有工程**：阅读项目中相关代码，识别现状、可复用模块、相关接口（**先于思考**，为步骤5的"现状盘点/影响面分析"提供代码依据）。**进入工程第一步先做 git 状态快照（O-2）**：执行 `git -C <project_path> status --short` + `ls -ld <project_path>/.git` 做 **`.git` 三形态判别**：**目录**=普通 git 仓库 / **symlink**=repo 独立仓（`.git` 指向 repo 管理目录，父仓 `.gitignore` 忽略子仓、父仓根目录 `git diff` 恒为空）/ **普通文件**（内容以 `gitdir:` 开头）= **git worktree 成员**（`git status` 正常，勿误判为异常；project_id 归主仓见 [references/dir_and_metadata.md](../references/dir_and_metadata.md)「project_id 与 branch 语义」F1）；记录三态（staged / unstaged / untracked）；repo 多仓工程**禁止**在父仓根目录用 `git diff` 判定子仓改动归属。**必须同步执行「现有功能覆盖度检查」**（防重复实现机制，完整规则见 [references/necessity_check.md](../references/necessity_check.md)）：对 §3 每个新增需求点，全工程检索关键词 → Read 命中处上下文（≥20 行，消费点必须追行为链）→ 三类判定（已覆盖/部分/未覆盖）——**结论写入 §2 的「2.X 现有功能覆盖度检查」子段 + §5 预筛表「是否已覆盖」列**。本检查在 §2 现状盘点之后、§3 新增需求点之前执行。跨工程/多需求场景按**最小判定**读取（建议 20–40 行/命中点），不追完整实现，实现细节留步骤 4。
   - **多仓需求（用户点名 ≥2 个工程）**：当前工作区根仍按 `project_intake` 解析；被点名的其它工程作为**只读参考**记录 `{project_path, branch, HEAD, 文档来源}`，只读 `00_overview` + 相关章节前 50 行做有界 KEYS 匹配，不触发 `project_intake` 的多根 L1 阻断。产物 §2 增加「分析范围」表（工程/根路径/分支/HEAD/文档来源/是否 Read 实证），§2.X 覆盖度表增加可选「工程」列；参考仓（如驱动仓）只作证据，不写入工程产物。
5. **思考分级（L1：决策记录）**（按 [references/mcp_per_step.md](../references/mcp_per_step.md)「通用前置·分级思考」段执行）：本步骤为 L1，不调用 sequential-thinking；结构化决策字段记入 `.decision_anchors.json`（见 [references/decision_anchors.md](../references/decision_anchors.md)「L1 决策记录契约」） = 需求分解 → 现状盘点（基于步骤4读码结果） → 影响面分析（基于步骤4读码结果） → 待决策项识别 → 待决策倾向自审（逐条回溯现状盘点/影响面证据，主动找反证；无反证保留、有反证修正并记反证依据）。**若步骤2有历史参考，在此处「历史参考」小节记录命中工单 id 与要点，作为思考输入**
6. 使用 Write 工具写入 `{ICODE_OUT_DIR}/00_init.md`（模板见下文；**按 [产物写入粒度](../references/execution_model.md#产物写入粒度) 整段落盘，禁止把同一章节拆成几十次小改**）。**第 6 节链路图初稿**（一图流总览）：before 画步骤 4 读码所得现状链路（关键节点标 file:line），after 画构思的改动后链路并标 `[+]`/`[~]`/`[-]`，改动点清单对齐第 3 节新增需求点；无参数/信息不足时画已知部分 + `?` 待补，**不得整节留空或仅写"待补"**
7. 完善步骤 1 已创建的 `{ICODE_OUT_DIR}/.ico_metadata.json`：

   ```json
   {
     "requirement": "{用户输入的原始需求，无参数时填空字符串}",
     "created_at": "当前时间",
     "status": "init_in_progress",
     "completed_steps": ["0"],
     "code_files": [],
     "requirement_summary": "{基于粗略需求的一句话摘要，≤100 token；无参数时填空字符串}",
     "requirement_points": [],
     "keywords": "{≤8个技术关键词数组，无参数时填空数组}",
     "workload_estimate": "small|medium|large（4 维度 max 算法，见步骤9）",
     "workload_reason": "{≤80 token 一句话评估理由}",
     "indexed": false,
     "ticket_id": "{在 create 前按工程名+N 规则生成的非空唯一 ID}",
     "schema_version": 3,
     "workflow_gate_schema_version": 1,
     "thinking_gate_schema_version": 1,
     "mcp_gate_schema_version": 2
   }
   ```

   > **控制面接线**：原子出生已在步骤 1 的空目录阶段完成。本步骤只原子合并 `requirement_summary/requirement_points/keywords/workload_*` 等业务字段；不得再次调用 `create`，也不得改写 `ticket_id/created_at/status/completed_steps/indexed/project_path` 等受保护字段。
   >
   > **出生默认值**：`create` 已为 init/debug-init 出生 seed `semantic_decisions: []` 与 `requirement_deltas: []`。空数组表示「尚未决策/尚无增量」，由步骤 1 plan 按需填充；步骤 0 不需要提前拍板，`--strict` 的 workflow gate 因此对新建工单直接通过存在性检查。
   >
   > **`requirement_points` 上限**：它是**索引检索摘要**，schema 上限 8 条；§3 的完整需求点可以更多，二者不是一一对应。超过 8 条时按模块/能力合并，完整细节留在 `00_init.md`。

   **`--debug` 模式差异**（详 [references/debug_mode.md](../references/debug_mode.md)）：
   - `status` 改为 `"debug_in_progress"`（不是 `"init_in_progress"`——下游易识别）
   - **新增字段** `"debug": true`（metadata 元数据标志，明确标识此工单是 debug 孪生）
   - `ticket_id` 使用 `debug:<工程>-<N>` 类本地唯一非空 ID（debug 工单仍永不写入 index.json）
   - `project_path` = 当前工程根绝对路径（`git rev-parse --show-toplevel`；非 git 仓库 = pwd）。正常工单的 `project_path` 在索引条目里，debug 不入索引 → 只能写进 metadata 作产物唯一回追锚点（写错副本时能凭 metadata 识别真实位置）
   - `workload_estimate` / `workload_reason` 可省（debug 工单不需要工作量评估）
   - `indexed` 永远是 `false`（debug 工单永不索引）

8. **写入全局索引**（步骤7之后立即执行）：**vNext 工单走 `python3 tools/icode_control.py index-write --ticket-dir {ICODE_OUT_DIR}`**（内置锁+写前重读合并+schema 校验+原子写+写后唯一性验证；`ticket_id` 已在 `create` 前生成）。legacy 工单仅只读，需先显式迁移才能写索引；控制面不可用时 fail-closed，禁止直写 `index.json`。索引条目语义如下：
   - `ticket_id` = `{工程名}-{N}`（工程名取 `project_path` 的 basename；N 为当前 `.icode_output_N` 的 N）。**工程名冲突处理**：若索引中已存在相同 `{工程名}-{N}` 但 `project_path` 不同的条目，ticket_id 追加 `project_path` 的短 hash 后缀（如 `myproject-1-a3f2`）以保唯一
   - `project_path` = 当前工程根绝对路径
   - `out_dir` = `.icode_output/.icode_output_{N}`
   - `requirement_summary` / `keywords` / `workload_estimate` / `workload_reason` 取自步骤7 metadata；`requirement_points` 暂为空数组
   - `has_00_init` = true，`has_plan` = false，`status` = `init_in_progress`，`created_at` = 当前时间，`last_used_at` = 当前时间（首次写入=created_at），`hit_count` = 0，`stale` = false，`stale_reason` = null，`stale_checked_commit` = null，`created_commit` = `git rev-parse HEAD`（只读，非 git 仓库为 null），`created_branch` = `git rev-parse --abbrev-ref HEAD`
   - `index-write` 在索引锁内写前重读合并、schema 校验和写后唯一性验证，并原子置 metadata `indexed=true` + 追加 `index_updated` 事件

   **`--debug` 跳过写索引**（**硬门，防误索引**）：
   - 步骤 7 metadata 已写 `"debug": true` → 步骤 8 入口先**判 metadata.debug**，若是 `true` 则**整段跳过**：
     ```python
     if metadata.get("debug") is True:
         print("▶ debug 模式：跳过 index.json 写入（不入全局索引、不入 LRU）")
         return
     ```
   - **未跳过的后果**：debug 工单被错误索引会污染 `/icode status` 列表 + 历史检索 + 跨工程查询（与设计意图"独立孪生"违背）——属于硬阻断错误
   - **强证据场景**：`/icode list`、`/icode status` 检索、段零工程文档检索、SWE bot 跨工程查询均依赖 index.json——debug 工单不入索引 = 不进入这些场景（**这就是设计意图**）
9. **工作量评估 + 入口建议**（自动给用户判断，省"我也不知道该 start 还是 fast"的纠结）：

   **`--debug` 模式差异**（详 [references/debug_mode.md](../references/debug_mode.md)）：debug 工单**跳过本步骤全部评估逻辑**（`workload_estimate` / `workload_reason` 不写，见步骤7；不索引也无需评估），**不输出**「下一步建议」入口块，改为输出 **debug 对照说明**：
   ```
   ## debug 对照说明
   📌 本工单是 debug 孪生（debug: true），不入索引、不参与主流程，产物仅供与正常工单并列对照研读（设计意图，见 references/debug_mode.md）。
   📁 产物目录绝对路径 = `{ICODE_OUT_DIR}`（创建时已打印 📁 行；metadata 同时记录 `project_path` 供回追）。若该目录被 gitignore，git status 不会提示写入位置，以绝对路径为准。
   ⛔ 不进入修复流程：debug 工单不支持 /icode plan / /icode start / /icode fast（L1 阻断）。
   ```

   **完成提示条件**：用户明确“不写正式历史”时，省略“如需正式修复”建议；否则可在上述说明后追加“如需正式修复：请用 /icode init（不带 --debug）新建正常工单走主流程”，仅解释入口，不自动执行。

   - **4 维度信号**：
     1. 需求点数：`requirement_points` 数组长度
     2. 涉及文件数：`code_files` 数组长度
     3. 跨模块数：`code_files` 顶层目录数（如 `src/foo.c`/`include/bar.h` → 2 个顶层目录 `src`/`include`）
     4. 大改词命中：`keywords` 数组 + `00_init.md` 第 3 节文本中扫大改词典
   - **大改词典**：`重构` / `大改` / `跨模块` / `架构` / `迁移` / `拆分` / `整合` / `refactor` / `migration` / `overhaul`
   - **各级阈值**（任一维度落入即评该级）：

     | 维度 | small | medium | large |
     |------|-------|--------|-------|
     | 需求点数 | ≤3 | 4-6 | ≥7 |
     | 涉及文件数 | ≤5 | 6-15 | ≥16 |
     | 跨模块数 | 1 | 2-3 | ≥4 |
     | 大改词命中 | 0 | 1-2 | ≥3 |

   - **算法**：4 维度分别评 small/medium/large，**取 max**（最严原则，宁可高估不低估），写入 `metadata.workload_estimate` + `metadata.workload_reason`（≤80 token 理由）
   - **入口建议**（按评估等级自动给）：
     - `small` → 推荐 `/icode fast`（1 轮无对抗，省 35% 时间，适合单文件/小改）
     - `medium` → 推荐 `/icode start`（3 轮对抗保险）
     - `large` → **必须** `/icode start`（多轮对抗 + 完整 deepcheck，跨模块/重构场景）
   - **输出建议块**（替换原"提示用户"语，格式固定）：

     ```
     ## 下一步建议
     📊 工作量评估：{level}
     理由：需求点 N / 涉及 M 文件 / 跨 K 模块 / 命中 H 大改词
     
     💡 建议入口：/icode {start|fast}
     - /icode start：完整 3 轮对抗 + 完整 deepcheck（{适用情况}）
     - /icode fast：1 轮无对抗 + 单阶段 deepcheck（{适用情况}）—— {当前是否推荐}
     ```

   - **持续更新**：每轮对话结束前重评（需求点/文件数/大改词可能变化），刷新 metadata + 索引（仅刷 `workload_estimate`+`workload_reason`，不刷 `requirement_points` 防索引膨胀）。**debug 工单豁免本子段**（debug 不评估工作量、不写索引，见上方 debug 模式差异）
   - **保持向后兼容**：旧 metadata 无 `workload_estimate` 视为 `"medium"`（中性默认），不阻塞后续步骤

10. **理解核对清单（首轮同样适用）**：Write `00_init.md` 后，按「后续每轮对话」第 6 条的格式输出 5~10 条理解点（✅/🔴/🟢/❌）。该要求不限于后续轮次；首轮 `/icode init` 也必须输出，确保用户在进入 plan 前修正歧义。

### 后续每轮对话（同一会话内，由 AI 自主识别，无需用户敲命令）

`/icode init` 创建目录后，用户在**同一会话内**继续对话补充/修改需求时，AI 必须**自主识别**这是在迭代当前需求初稿，并按以下流程处理：

1. **先 Read 现有 `00_init.md`**，理解当前文档状态
2. 跟用户讨论（回答疑问、提出反问、澄清歧义）
3. **本轮对话结束前，必须用 Write 工具更新 `00_init.md`**，把本轮新信息合并进对应章节（**按 [产物写入粒度](../references/execution_model.md#产物写入粒度) 整段替换受影响的章节，同一章节本轮内重写不超过 2 次**），保持文档结构完整。**若本轮涉及现状（第 2 节）/改动方案/新增需求点（第 3 节）/影响面（第 4 节）任一变化，必须同步刷新第 6 节链路图**：before 按现状补充、after 反映最新改动方案（标 `[+]`/`[~]`/`[-]`）、改动点清单与第 3 节需求点保持一致（三者一致：图上标注 = 改动点清单 = 第 3 节需求点）--链路图是「截至当前最终改什么」的总览锚点，多轮结论须收敛于此图而非淹没在正文文字里。**若本轮新增或修改了第5节待决策项，或本轮改了第2/4节（现状/影响面）导致第5节某倾向的证据基础变化**，须对受影响的倾向补跑「待决策倾向自审」（回溯第2/4节证据点找反证、证据须 Read/Grep 实证），结果回写第5节（已查无反证+证据点 / 已修正+反证 / 无代码证据-留步骤1 ADR），**并更新一行反证搜索简记（grep/Read 了哪些候选反证点、结论；保留最新、历史见 git diff），使后续可验证非空泛"已查无反证"**
4. **刷新全局索引条目**：从 `00_init.md`「3.新增需求点」提炼并先合并回 metadata 的 `requirement_summary/requirement_points/workload_*`，再调 `index-write --ticket-dir {ICODE_OUT_DIR}` 同步索引。`requirement_points` 仅在步骤0首轮和步骤1完成时刷新，`workload_*` 每轮重评。禁止直写 index。
5. 不需要等待用户说"结束"才落档，**每轮都增量更新**

6. **理解核对清单（本次新增·每轮触发）**：AI 主动列出对当前需求的理解点（5~10 条），用户逐条确认/修正。

   **目的**：防 plan 阶段才发现需求歧义（init 是被动等用户补充，缺少 AI 主动核对机制——icode 已知痛点）。

   **触发**：每轮对话结束前、Write `00_init.md` 之后**额外输出**理解核对清单（不替代 00_init.md 增量更新，是叠加输出）。

   **格式**（每条独立）：
   - ✅ [已理解]（简述 + 证据/推断来源）
   - 🔴 [待澄清·高影响]（缺失会显著改变结果的具体歧义点 + 需 user 补充的方向）——**高影响待澄清最多 3 个关键问题**，超 3 个按影响度取 top3，其余转 🟢 按假设处理
   - 🟢 [待澄清·低影响]（不影响推进的歧义点）——**AI 显式写「假设：X」进 §5 待决策项，先按假设推进探索版**，不阻塞对话
   - ❌ [我误解了]（AI 主动纠错 + 修正方向）

   **分级规则**（治「一次列一堆问题」）：⚠️ 待澄清按影响度分级——🔴 高影响（缺失会显著改变结果：核心目标/关键边界/交付标准/外部依赖）才问用户，**预算 ≤3 问**（对齐"用户负担=问答数"原则，宁少问勿多问）；🟢 低影响（不影响推进：次要格式/命名/默认值/内部实现细节）不问用户，AI 写「假设：X」进 §5 待决策项 + 先做探索版，用户后续可随时修正

   **提问纪律**（治「问了本该自查的问题」「顺序依赖未决」「无推荐答案」三类低质提问；不新增问答数）：
   - **前沿依赖排序**：🔴 高影响待澄清 ≥2 时按依赖关系分轮——问题 A 的答案会改变问题 B 的题意时，B 排后轮，不提前问"答案取决于还没答的问题"；每轮仍 ≤3 问，只优化顺序不增问数
   - **提问前自查门**：任何待澄清问题先自查能否 Read/Grep/历史工单/子代理查到——**查得到就不问**（查事实是 AI 职责，不是用户的）
   - **每题带推荐答案**：问用户时每题附 `➡️ 推荐答案`（可走 AskUserQuestion 推荐选项），用户只需确认或修正，无需从零构思

   **典型条目**：
   - 对需求的**核心目标**理解（如"实现目标是 X，不是 Y"）
   - 对需求**范围**理解（如"包含 A/B/C，不含 D"）
   - 对需求**边界**理解（如"边界值 b==0 时返回 ERR_DIV_ZERO，不是抛异常"）
   - 对需求**异常处理**理解（如"输入非法时返回错误码，不 abort"）
   - 对需求**性能/资源**约束理解（如"O(1) 空间，不引入新依赖"）
   - 对需求**接口风格**理解（如"返回值风格 vs result 指针输出"）

   **用户回复处理**：
   - 用户逐条修正（`❌ 你误解了，应该是 X`）→ AI 据此更新 00_init.md §3 需求点 + §6 链路图
   - 用户确认（`✅ 都对`）→ 进入下一轮或用户决定进入 plan
   - 用户不回复 → 不强制阻断（柔性提示，跟现有 icode 风格一致）

   **协同关系**：本段是本次新增能力（每轮对话末 AI 主动列核对清单），与 init 步骤原有的"被动等用户补充"形成互补——之前 init 只能被动听用户说，现在每轮末 AI 主动核对。

**判定"是否还在迭代当前 init"的依据**：

- 最新 `.icode_output/.icode_output_N/` 目录的 `status` 为 `init_in_progress`
- 当前用户消息是对该目录中 `00_init.md` 内容的补充/修改/澄清，而非另一个独立任务

不属于上述场景时（例如用户开始让你写代码、查别的 bug），就按正常对话处理，不要触发文档更新。

## `00_init.md` 模板（轻模板，每轮都填，信息不足处写"待补"）

> 模板外层用 4 反引号围栏，以支持第 6 节链路图内嵌 ```text``` 代码块。

````markdown
# 需求初稿：{标题，基于讨论内容自动生成}

> 本文档由 `/icode init` 生成，随对话增量更新。运行 `/icode start` 或 `/icode plan` 可基于本文档进入步骤1。

## 1. 背景与目标

{为什么要做这件事；业务/技术背景；预期效果}

## 2. 现状盘点

{涉及哪些现有代码/模块/已有功能；关键接口/数据流；参考文件路径}

- 涉及节点/模块：...
- 现有相关功能：...
- 参考路径：...

### 2.X 现有功能覆盖度检查（防重复实现机制，必填）

> 对 §3 每个新增需求点，**全工程检索**（不限本模块）确认现有代码无等价实现；有命中必须 Read 上下文（≥20 行）、消费点追行为链、再判定。完整执行规则见 [references/necessity_check.md](../references/necessity_check.md)。**"现有实现路径存在" ≠ "现有实现已覆盖需求"**——本检查是 §3 需求点定稿的前置，结论同时落 §5 预筛表「是否已覆盖」列。
>
> **跨工程时**：表格增加可选「工程」列（SDK/CLI/Viewer/参考仓），同一需求点可有多行；检索范围与只读参考仓按步骤 4「多仓需求」记录。

| 需求点（第3节编号） | 检索关键词（≥2 个同义变体） | 命中位置（file:line） | 行为链结论 | 判定（已覆盖 / 部分 / 未覆盖） |
|---------------------|----------------------------|----------------------|-----------|------------------------------|
| 需求点1 | 参数拦截 / 全局拦截 | 无命中 | — | 未覆盖（全工程检索无命中） |
| 需求点2 | 限流 / 节流 | src/foo.c:42 | 消费该值后做全局范围拦截，覆盖需求要影响的全部场景 | 已覆盖（复用 src/foo.c:42 或删除需求点） |
| 需求点3 | 事件上报 / 上报频率 | src/bar.c:88 | 只做数据通道（接收+转发），无判断行为 | 部分（边界：保留数据通道，判断环节加在消费点之后） |

- **反推自检**：每个需求点一行，**不得静默跳过**（零命中也写「未覆盖（全工程检索无命中）」）；每个命中处都 Read 了上下文、消费点追到了行为（消费后做了什么）；「已覆盖」判定必须有行为链证据 + 覆盖范围说明

## 3. 新增需求点（A/B/C 三档分列，反偷懒第 26 条）

> 修复 bug 工单必填三档；纯功能开发可参考分档但非强制。A 档=根因修复（必做），B 档=兜底防御（可选），C 档=后续工单（范围外）。详见 反偷懒第 26 条。

### A 档·根因修复（必做，最小修复）
- [ ] A1: <根因修复点>  file:line

### B 档·兜底/防御（可选增强，需确认）
- [ ] B1: <兜底点>  触发条件 / A 修复后是否还会触发

### C 档·后续工单（范围外，另开工单）
- [ ] C1: <配置审查/诊断增强/相关项>

## 4. 影响面与关联模块

{需修改/新建的文件；调用方/被调用方；跨节点协同点}

- 需新建：...
- 需修改：...
- 上下游依赖：...

## 5. 关键问题与待决策项

{当前讨论中尚未明确的点，显式列出；步骤1接力时知道哪些是已决、哪些是待定。每项须标初始倾向+证据点回指（file:line/接口，非节级；纯设计/产品偏好项确无代码证据时记"无代码证据-留步骤1 ADR"，不得编造证据点），倾向经思考阶段「待决策倾向自审」校验（主动找反证，无反证保留、有反证修正）并把审计结果（已查无反证+证据点 / 已修正+反证 / 无代码证据-留步骤1 ADR）持久化在本节。**倾向为步骤0初步建议，步骤1 ADR 须独立评估，不得直接照搬**}

**本节包含三部分**：① 待决策项列表（每条须标倾向 + 证据点 + 自审结果）② **可执行性预筛**（init 阶段反推核心机制，治「需求级早期可执行性盲区」，详见下方子段）③ **前提假设实验表**（init 阶段反推核心机制，治「前提假设未验证」盲区，详见下方子段）

- [ ] 待决策1：...（候选 A/B/C；倾向 B，依据：第2节 src/foo.cpp:42 接口X 可复用；自审：已查无反证）
- [ ] 待决策2：...

### 可执行性预筛（init 阶段反推核心机制，治「需求级早期可执行性盲区」）

- **目的**：init 阶段的需求能否在现有架构下实现，**没有早期反推**——只等 PLAN 才评估，明显不可行的需求要等 PLAN 才发现，重做成本高。**本节在 init 阶段就对每条需求做粗粒度可执行性预筛**：对照 §2 现状盘点快速评估每条需求的实现路径是否存在（**是** / **否（说明原因）** / **需架构调整**），让用户在步骤1启动前就能识别「不可行需求」并及时调整范围
- **与「待决策项」的关系**：待决策项管「多种方案选哪种」，可执行性预筛管「需求本身能不能落地」——前者是设计选择，后者是需求筛选，两者互补。**待决策项倾向先经过可执行性预筛，再做倾向自审**——若预筛结果为「否」，倾向自审时该待决策项直接标「需求不可行，建议删除或重定义」
- **格式**（每条需求一行）：

  | 需求点（第3节编号） | 现有实现路径 | 是否已覆盖（§2.X 结论） | 是否可执行 | 需架构调整 |
  |----------------------|--------------|------------------------|------------|------------|
  | 需求点1 | 第2节 src/foo.cpp:42 接口X 可复用 | 否 | 是 | 否 |
  | 需求点2 | 无现成路径，需新增 Y 模块 | 否 | 是 | 是（需新增 Y 模块 + 调整接口 Z） |
  | 需求点3 | 与现有 W 模块冲突 | 是（src/foo.c:42 已实现全局拦截） | 否（已有实现，重复） | — |

- **必填列**：需求点（回指第3节编号）/ 现有实现路径（基于 §2 现状盘点，未知写「未知-待步骤4 调研」）/ **是否已覆盖（取 §2.X 覆盖度检查结论：`是（file:line）` / `否` / `部分（边界见 §2.X）`）** / 是否可执行（`是` / `否（原因）` / `需架构调整（说明）`）/ 需架构调整（`是` / `否` / 仅在「需架构调整」时填具体调整项）
- **反推自检**（写在表后）：
  - 每条需求都有一行，**不得跳过任何需求点**
  - 「否」的需求点必须**有具体原因**（不能写「不可行」了事），且必须给出建议（删除 / 重定义 / 拆分到后续工单）
  - 「需架构调整」的需求点必须**列出具体调整项**（哪些模块/接口/数据结构），供步骤1 plan 阶段重点关注
  - 与 §2 现状盘点交叉验证——每个「是」的判断必须有 §2 的现状证据（已存在的接口/模块/模式）
  - **「是否已覆盖」列与 §2.X 交叉验证**：标「是（file:line）」的需求点**必须降级或删除，不得继续设计**；标「部分」的必须写明与现有实现的边界（新实现补哪一段、在哪个环节衔接）
- **零命中场景**：所有需求都标「是」且「否」——init 阶段初判很常见，但不豁免此表，**仍须填写**（防止「未经显式判断就默认可执行」导致下游返工）

### 前提假设实验表（init 阶段反推核心机制，治「前提假设未验证」盲区）

- **目的**：现有验证全是「代码验证」（断言/对抗/Reverse 只验证代码实现），**没有「需求前提假设的验证」**——需求依赖的外部事实（硬件行为、数据格式、第三方库行为、性能假设、因果假设）若与事实不符，设计全错，且要等 deepcheck/实机才暴露。本节把外部前提显式列出 + 设计最小实验，让不可靠前提在方案定型前暴露
- **触发条件**：**仅当需求依赖无法从代码 Read/Grep 验证的外部事实时才建表**——能代码验证的前提直接标注验证方法，不设计实验（防过度设计）
- **与「可执行性预筛」的关系**：预筛管「需求能否在现有架构落地」（结构判断），本表管「需求依赖的外部事实是否成立」（事实验证），互补不替代
- **格式**（每条外部前提一行）：

  | 前提假设（回指§3需求点） | 依赖的外部事实 | 能否代码验证 | 最小实验设计（单一变量） | 成功信号 | 失败信号 | 状态 |
  |--------------------------|----------------|--------------|---------------------------|----------|----------|--------|
  | "上报 10Hz 所以超时 200ms 安全"（§3-A1） | 设备上报频率 10Hz | 否 | 仅改超时为 1 周期实测上报间隔 | 实测间隔 ≤150ms | 实测间隔 >150ms | 未验证 |
  | "改 X 就能解决 Y"（§3-A2） | 因果假设 | 否 | 仅改 X 跑复现场景 | 复现率降为 0 | 复现率不变 | 未验证 |

- **必填列**：前提假设（回指§3编号）/ 依赖的外部事实 / 能否代码验证（`是`→注明验证方法不设计实验；`否`→进实验设计）/ 最小实验设计（**单一变量**：改什么、怎么测）/ 成功信号 / 失败信号 / 状态（init 默认 `未验证`，实证后更新）
- **回收路径**：能代码验证 → init/plan 用 Read/Grep 实证回填状态；需实验 → 对话中或实施前做最小实验回写。状态演进 `未验证`（默认）→ `已验证` → `已证伪`；**已证伪必须回写 §3 需求点（删除/重定义）+ 对话摘要末轮证伪记录**，plan 不得沿袭证伪假设
- **反推自检**（写在表后）：
  - 每条外部前提一行，不得静默跳过——无外部前提时写「无外部前提（均可代码验证）」，不豁免声明
  - 进实验设计的假设**必须同时有成功 + 失败信号**（不能只写成功）
  - 实验必须**单一变量**（防归因不清）
  - 「能代码验证」标注须有 §2 的 Read/Grep 依据（与现状盘点交叉验证）

### 语义决策识别（workflow gate 前置，与「待决策项」互补）

- **目的**：识别哪些待决策项会**改变外部行为**（同一输入在不同选择下行为不同）——这类决策不能靠"最保守/最安全/通常如此"代替用户选择，必须显式进入 `semantic_decisions` 合同并等用户确认（机器门禁，见 [SKILL.md「工作流硬门禁」](../SKILL.md) + [mcp/workflow-gate/gates.json](../mcp/workflow-gate/gates.json)）
- **触发识别**（命中任一即进语义决策清单）：同一输入存在 ≥2 种会改变外部行为的处理方式；结论含"待确认/未定义/需要选择/策略不唯一"；需决定允许·拒绝·合并·替换·保留·迁移；需决定存活身份·冲突优先级·兼容阈值·失败语义；当前证据只能说明缺机制不能唯一推导期望行为
- **格式**（在第5节待决策项下追加，每条一行）：`语义决策候选：<维度> — 候选A/B/C（改变外部行为点）— 倾向<X> — 待用户确认`
- **与「待决策项」区分**：普通待决策项（不改变外部行为/纯实现细节）不进 `semantic_decisions`；只有**策略选择**才进。步骤1 plan 收尾时把本节标记的语义决策候选**写入 metadata `semantic_decisions`**（`status=resolved` 需 `user_confirmed=true`）
- **零命中场景**：本需求无策略不唯一 → 写"无语义决策候选"，不豁免声明（防"未经显式判断就默认无歧义"）

## 6. 链路图（最终改动总览）

> 本节是本次需求「最终改什么」的一图流总览，**每轮对话增量覆盖更新**，图始终反映截至当前的全部改动：读者一眼可见修改前后链路差异 + 改动落在哪一环，多轮讨论的结论收敛于此图，不被正文文字淹没。
> - **init 直出**：before = 现状链路；after = 新增功能后的链路
> - **log 转出（修复需求）**：before = 带 bug 的当前链路；after = 修复后链路
> - **log 转出与 §7.5 一致**：log 转出时若 `log_analysis.md §7.5`（用户可读的修复前后对照）触发，`00_init.md`（**log 修复需求版**）第 4 节链路图 before/after 必须**由该图压缩而来**——节点边界、未定因果和 `[+]`/`[~]`/`[-]` 改动点不得相互矛盾；面向计划实施可保留 file:line/模块锚点，不必重复整张 Mermaid 图（init 直出版对应第 6 节；契约见 [steps/log.md](log.md)「修复前后对照契约」）
> - 产出时用 ```text``` 代码块画 ASCII 箭头图；信息不足时画已知部分、未定节点标 `?`，**不得整节留空或仅写"待补"了事**

**图例**：`[+]` 新增 ｜ `[~]` 修改 ｜ `[-]` 删除 ｜ `?` 待补/未定

### 修改前（before）

```text
{从入口到出口的调用/数据流 ASCII 图，关键节点标 file:line 或模块名}
调用方 --A--> 模块X.foo(src/foo.c:42) --B--> 出口
```

### 修改后（after）

```text
{同结构 ASCII 图，在改动节点上标 [+] [~] [-]，与 before 同布局便于对比}
调用方 --A--> [~]模块X.foo(src/foo.c:42) --B--> [+]模块Z.guard(src/z.c:8) --C--> 出口
```

### 改动点清单（图上每个 `[+]`/`[~]`/`[-]` 标注 = 本清单一行；每行「关联需求点」回指第 3 节需求点，一个需求点可对应多个改动点）

> **跨工程时**：增加可选「工程」列，标明改动落在哪个工程；同一改动点跨多工程时分行走。

| 类型 | 位置 (file:line / 模块) | 改动说明 | 关联需求点 |
|------|------------------------|---------|-----------|
| `[~]` | src/foo.c:42 | 修改 foo 逻辑 | 需求点1 |
| `[+]` | src/z.c:8 | 新增 guard 节点 | 需求点2 |

## 对话摘要（可选）

{按时间顺序简记每轮关键结论；可选，便于回顾本次讨论的演进。**末轮特别要求**（v2 新增）：若本次讨论中出现方案证伪/回退/方向变更（如实机发现原方案不可行、改用替代方案），末轮必须明确记录"原方案 X 不可行/已回退，改用方案 Y"（若证伪依赖外部模块/库，记录模块名 + 当时 commit，便于后续 `/icode status --verdict --dependency` 标注启用硬复活）--该末轮结论是历史检索 `unknown` 工单注入时扩读的关键（捞最终方向，详见 [../references/thinking_detail.md](../references/thinking_detail.md)「历史参考小节」），也是 `/icode status --scan` 批量识别证伪信号的扫描点；末轮缺失或未写清证伪，会导致错误方向工单继续被当正面启发注入误导新需求}

- 轮次1：...
- 轮次2：...

## 7. 4 维度验证清单（功能需求版，**init 工单必填**）

> **目的**：**修 bug 4 维度闭环在功能需求版的设计阶段前置**——同事提示词"开始修复，修复后做代码 review 修复，确保没有逻辑 bug 和副作用，确保没有竞态死锁问题，确保解决了日志反映的问题"4 个维度，**对功能开发同样适用**（不是 bug 修复专利）。本节在 init 阶段就把 4 维度作为设计要素前置考虑，由步骤1 plan 读入并固化到 `03_plan_final.md`，由 04_code 末尾 "Code Review Fix" 复检核对实施是否与设计一致。
>
> **与 log 工单 §5 "4 维度验证清单"的对称结构**：init 工单是功能需求（无根因 H），log 工单是修复需求（有根因 H）。init 工单 §7 维度 1 标 N/A（无根因），维度 2/3/4 同样必填。
>
> **缺一不可的章节**（**与 §1-§6 一起共 7 个章节**，缺 §7 = 设计遗漏 = 04_code 复检必失败）

### 维度 1 根因闭环 — N/A（init 工单无根因）

> init 工单为功能开发，无既有 bug 与根因 H，本维度**不适用**，跳过。

### 维度 2 逻辑 + 扩大修改（设计前置）

{**功能需求版设计前置**：列出本功能涉及的逻辑点 + 预期修改范围}

- **5 类逻辑点预判**（边界 / 状态 / 异常 / 时序 / 数值）：
  - 边界：...（如：输入长度 0/极值/空指针的场景）
  - 状态：...（如：状态机新增状态 X 的不可达态/转换漏处理）
  - 异常：...（如：错误返回路径/资源释放）
  - 时序：...（如：异步/回调/事件顺序）
  - 数值：...（如：溢出/精度/单位换算）
- **预期修改范围（最小侵入边界）**：列出本次新增/修改的 file:line 候选
- **优雅度6条预判**（复用优先 / 风格对齐 / 调用链模式一致 / 最小侵入 / 接口克制 / 调用路径选择）

### 维度 3 竞态死锁（设计前置）

{**功能需求版设计前置**：本功能涉及的并发/重入点}

按工程相关性裁剪的强制清单（不涉及的标 N/A）：

- □ 锁顺序（多锁获取是否全局一致）
- □ 重入安全（持锁时被回调是否死锁）
- □ 临界区最小化（持锁时间/锁粒度）
- □ 超时（阻塞操作是否有超时兜底）
- □ 资源竞争（读写竞争/双释放/use-after-free）
- □ 原子性（复合状态修改是否原子）
- □ 内存序（跨线程可见性）
- □ 死锁四要素（互斥/占有等待/不可剥夺/循环等待）
- □ 中断/回调上下文（是否能 sleep/持锁进入用户态）
- □ 异步/Future（是否设超时/回调异常）

### 维度 4 日志反映（设计前置）

{**功能需求版设计前置**：本功能涉及的日志覆盖点}

- **关键路径日志覆盖点**：本功能涉及的状态机跳转 / 外部交互 / 错误返回 / 决策分支 / 降级重试 日志候选
- **日志级别**：ERROR / WARN / INFO / DEBUG 各适用场景
- **日志风格一致**：复用项目既有日志库/格式（spdlog / LoggerManager / ROS_LOG 等）
- **无敏感信息泄露**：密码/密钥/token/IP 不应进日志

````

## 强制规则

- **每轮都更新**：任何一轮对话结束前都必须 Write 一次 `00_init.md`，即使本轮只是细微调整，也要落档
- **不自动串联**：即使讨论已经非常充分，也不主动跳到步骤1。等用户显式运行 `/icode start` / `/icode plan`
- **保持模板结构**：无论信息多少，7 个章节都要存在（§1-§5 背景/现状/需求点/影响面/待决策 + §6 链路图 + **§7 4 维度验证清单**），不足处写"待补"。**§7 对 init 工单必填**——同事提示词 4 维度在功能开发同样适用，缺 §7 = 设计遗漏 = 04_code 复检必失败
- **链路图每轮同步**：第 6 节链路图是「最终改什么」的一图流总览，每轮涉及现状/改动方案/需求点/影响面变化时必须同步刷新，**before/after 必须是具体 ASCII 链路**（节点 + 箭头 + file:line 或模块名锚点），不得整节留空或仅写"待补"（信息不足时画已知部分 + `?` 标未定节点）
- **链路图一致**：图上每个 `[+]`/`[~]`/`[-]` 标注在改动点清单有对应行、反之亦然；改动点清单「关联需求点」必须回指第 3 节某需求点（一个需求点可对应多个改动点），不得矛盾或遗漏；after 图改动点必须能回指 file:line/模块
- **链路图与 §7.5 一致**：log 转出时若 `log_analysis.md §7.5` 已触发同图对照，`00_init.md`（log 修复需求版）第 4 节链路图 before/after 由该图压缩而来，节点边界/未定因果/`[+]`/`[~]`/`[-]` 改动点不得矛盾（init 直出版为第 6 节；详见 [steps/log.md](log.md)「修复前后对照契约」）
- **status 维持 `init_in_progress`**：每次更新文档时，metadata 的 `status` 保持 `init_in_progress`（等步骤1启动消费时，由步骤1切换）

## 与步骤1的衔接

`/icode start` / `/icode plan` 启动时，如果检测到**当前最新目录只有 `00_init.md`（仅含 `.ico_metadata.json` + `00_init.md`，无 `01_plan.md` 等其他步骤产物）**，则：

1. **复用**该目录（不创建新的 N+1 目录）
2. 将 `00_init.md` 内容作为步骤1的需求输入（优先级高于命令行参数；命令行参数若有，仅作为补充上下文）
3. 步骤1完成后正常切换 `status` 为 `plan_done`，`completed_steps` 追加 `"1"`

详细衔接规则见 [01_plan.md](01_plan.md)。
## 决策锚点（步骤0 完成后写）

步骤0 首轮 + 每轮对话后，若 `metadata.anchors_enabled != false`，Write/刷新 `{ICODE_OUT_DIR}/.decision_anchors.json`：写 `requirement_digest` + `key_decisions`（待决策倾向）+ `design_4dims`（init §7 4 维度）。详见 [references/decision_anchors.md](../references/decision_anchors.md)。

## MCP 推荐（强证据二元化）
| MCP | 推荐级别 | 用途 |
|-----|----------|------|
| context7 | 🟢* | 库调研（用 React 19 还是 18？）--需求涉及第三方库时 |
| vision-bridge | 🟢* | 识别用户给的设计图/截图--用户给图时 |
| **cheap-research** | ⚪ | 本步骤正文无调用执行点（现状盘点走主会话 Read/rg；历史工单检索走确定性 Read index.json 源1，见步骤 2）。retrieve_similar/summarize 可作可选增强，非强证据场景不评估。不接管决策：需求点抽取/4 维度验证清单/链路图绘制走主会话 |
| memory | 🟢* | read_graph 查跨工单偏好--本工程有历史工单时 |
| playwright | ⚪ | 本步骤不推荐 |

**媒体能力路由（init 专用，真源：[media_routing.md](../references/media_routing.md)）**：

`🟢*` 标签需**显式判定**后才执行 ToolSearch——防止"用户文字描述截图"被误判为"已传图"而触发空调用报错（实测盲区，纯文本模型或 vision-bridge 未装时必现）。复用模式见用户级 skill `tb-attachment-default-hint` 的 Variant B 段。

- **触发条件**：用户**实际传图**（系统消息含媒体附件 / 用户消息含本地图片路径 / 用户消息引用了前序消息中的图片）。**仅文字描述"截图/设计图"无实际附件 → 不触发**。
- **先路由**：宿主明确证明当前 session 支持媒体输入 → `native`；明确纯文本或能力未知且 bridge 健康 → `bridge`；两者均无 → `text_only`。禁止用试传图片探测未知能力。可执行 `python3 tools/media_router.py route --mode auto --native <supported|unsupported|unknown> --bridge <available|unavailable|unknown> --task <general|diagram|schematic|...>` 留下决定。
- **native**：直接由当前强多模态会话分析，结果绑定文件 hash、页/裁剪/DPI、session model 与 prompt profile；不得因为 bridge 已安装而降级替换。
- **bridge/dual**：优先使用带来源的 `analyze_media_evidence`；旧 bridge 只能 `analyze_media` 时补写同等 evidence record。MCP 工具不可见但 CLI 可用时执行 `<server.py 目录>/.venv/bin/python <server.py> --analyze-evidence <图片路径> ...`。
- **text_only**：仅记录已确定提取的文字/元数据和“视觉区域未分析”缺口，不假装看过原图。识别结果写入 §2 现状盘点或 §3 需求点。
- **不触发**（最常见）：用户仅文字描述"截图/设计图"无实际附件 → 🟢* → ⚪，不评估不声明

**强制约束**：🟢/🟢*/⚪ 语义 + 双保险机制（执行步骤内嵌 + thinking_core gate）详见 [SKILL.md「MCP 调用覆盖强制化」](../SKILL.md) + [references/mcp_per_step.md「双保险机制」](../references/mcp_per_step.md)；本步骤表内的 🟢/🟢* 标注按上方真源判定。
