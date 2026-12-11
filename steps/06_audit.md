# 步骤 6 — 终极终审 + 出具报告 + 统一修复

**命令**: `/icode audit`
**产出**: `{ICODE_OUT_DIR}/06_audit.md`（含修复日志段）+ 回写 `{ICODE_OUT_DIR}/03_plan_final.md` 的「实现偏差备忘」段（6.2 第5步）
**会话**: 主会话

**报告先给决策摘要**：开篇用简短自然语言说明本次改了什么、实际验证范围、交付结论、尚未完成的验证及下一步。内部评分、候选 hash、回执和门禁纠正移入后续证据段；摘要只保留影响用户决策的事实，`verification_pending` 须解释具体待验项。随后完整履行本文件的追溯、七维检查、修复日志与债务要求，不以摘要代替证据，不新增产物文件。

> **共享技能路由**：终审证据收集前读取 [references/skill_routing.md](../references/skill_routing.md)，复核已命中技能的输出与实际代码/验证记录一致。
> **证据习惯真源**：主代理决定性证据复核、claim ledger 和交付分层统一执行 [references/evidence_and_verification.md](../references/evidence_and_verification.md)。
> **条件验收**：严格原始证据、视觉目标或阶段计划按 [串口、证据与阶段验收真源](../references/serial_evidence_stages.md)复查当前文件和实际多帧回执；provider success 不等于图像通过。终审报告与阶段报告分别履行既有职责，AI 必需项全通过后才生成当前阶段待确认快照，用户确认不能把 fail/inconclusive 改为 pass。

## fast 必要执行

有效 policy2 fast 的必要职责统一见 [audit 必要合同](fast.md#fast-audit)及其共享/条件引用；步骤开始的 compact 视图须来源校验有效。独立 Audit Read、七维追溯与新裁决不省略。full/start、legacy、不支持或视图失效时按本文件及真实 effective_mode 执行。

## 阶段覆盖与合规结束（强制）

先执行 [审查清单合同](../references/inspection_worklist.md)，生成 `audit_worklist.json`；独立联审真实实现/接口/调用方/测试，不复用 deepcheck 阅读。实际 Read 后优先用 `--paths-json` 按本 attempt 批量登记 audit phase（full/start 与 fast 共享；分组/单文件兼容及边界见清单合同）；触发共享变体/消费者或 timestamp 专项时，独立逐项评估完整 required_items，以 `inspection --phase assess --read-phase audit --check-id <ID> --assessment-json '<完整对象>'` 登记结论、理由与真实引用。缺项/阶段或 pending/fail 不得 success，N/A 也须具体理由；静态审查/模拟证据须说明边界，不能升级为实机已验证。源码 findings 校验行段/hash，无定位猜测保留 needs_more_evidence。清单与原有 coverage 并行必需，遗漏不能 success，审查不替代交付分层证据。

执行前读取[审查证据合同](../references/inspection_evidence.md)。只有实际完成本轮各阶段Read后，才写阶段覆盖声明及实际源hash：deepcheck写 `deepcheck_coverage.json`，audit写 `audit_coverage.json`，登记本attempt真实artifact回执。声明必须覆盖metadata.code_files全部文件；按 `effective_mode(metadata)` 统一解析：full为Reverse/Fixed/Free，实际fast仅Reverse，audit为独立Audit；fast升级full不可省阶段。已有hash/工具调用/历史确认行均不代替本轮Read。

预算耗尽或有未观察项：写 `coverage_status=partial|degraded`、`unobserved`、`debt_reason`；finish用degraded而非success，报告不得称流程规范全部通过，验证债务保留。控制面success拒绝缺声明、缺阶段、过期hash或未完成Dedup；degraded也要求真实声明回执与原因。编译成功不消除审查债务。


## 本步骤 L1/L2 检查项声明

按 SKILL.md「强制阻断边界矩阵」定义，本步骤触发的检查项：

| 级别 | 检查项 | 触发后行为 |
|---|---|---|
| **L1·致命** | 前置产物缺失（`03_plan_final.md` 或步骤 4 代码文件不存在） | 报错退出，提示先跑 `/icode merge` 或 `/icode code` |
| **L1·致命** | 当前工单是 debug 工单（`metadata.debug == true`） | 报错退出，提示：`/icode audit` 不接受 debug 工单（debug 工单不入索引、不参与主流程，纯作为正常工单的对照；详情见 [references/debug_mode.md](../references/debug_mode.md)） |
| **L1·致命** | 统一拓扑门禁 verdict=blocked（双活动实现根 / 子仓逃逸 / 未完成迁移 / cwd 不符） | 报错退出，输出冲突路径与各自 dirty/commit 情况，提示先 `/icode worktree --update` 或人工裁决（[references/worktree_isolation.md §3.8](../references/worktree_isolation.md)） |

**L3·重要**（矩阵段定义）：
- §6.7 视角 A（原始需求）失败 → 走 §6.2 强制修复流程（user 决定）
- §6.7 视角 B（limit）失败 → 同上（`limit_refs` 空数组/缺失时**先检测 03_plan_final 是否引用 limit，未引用才跳过**，引用则回补后实际核对——见 §6.7「空数组处理」）
- §6.7 视角 C（必要性）失败 → 同上（删除重复实现或改为复用现有实现）
- 6 维度评分有 ❌ → 走 §6.2 修复，**不阻断流程**

## 前置校验

> **读决策锚点**（启动时）：若 `metadata.anchors_enabled != false`，Read `{ICODE_OUT_DIR}/.decision_anchors.json`（不存在则跳过），获取上游关键决策摘要（requirement_digest/key_decisions/design_4dims/deviations/open_risks）作本步骤上下文，不替代产物。详见 [references/decision_anchors.md](../references/decision_anchors.md)。

检查 `{ICODE_OUT_DIR}/03_plan_final.md` 和步骤4创建的代码文件是否存在，缺失则报错。

> **模块文档检索（新增）**：在思考分级之前，Read `~/.claude/icode_data/project_docs/<project_id>/<branch_safe>/_meta.json` 取 `module_deps` 列表，对每个 dep 检 `~/.claude/icode_data/module_docs/<key>/_meta.json` 的 `current_commit` 是否与 `_meta.json.module_deps[].commit` 一致（不一致标 `⚠️ commit 漂移`，仍读但附警告）。命中模块的章节作为上下文**只进思考块，不写入产物文件**（audit 是消费方，模块文档已在 plan 阶段固化）。**降级**：路径不存在或 Read 失败 → 静默跳过本段，主流程继续。**复用缓存**：本 ticket 内已通过 01_plan / 02_review / 05_deepcheck 段零检索注入过的模块文档不重复 Read（`_inject_cache.json` 按 `(source, ref_id, slice)` 去重，slice=`section:<file>`，路径 `{ICODE_OUT_DIR}/_inject_cache.json`，与上游步骤共用同一缓存文件——参见 [references/dir_and_metadata.md](../references/ticket_storage_details.md)「注入缓存机制」段）。**前提契约**：同 02_review.md「模块文档检索」段——依赖上游段零检索已执行；`_inject_cache.json` 不存在时退化为全量 Read + 写 `▶ 步骤 6 模块文档检索退化：无 _inject_cache.json 可复用`。

### 前置：统一拓扑门禁（共享检查器）

> 进入终审前**必须**调用统一拓扑检查器（[references/worktree_isolation.md §3.8](../references/worktree_isolation.md)），verdict=blocked（双活动根 / 子仓逃逸 / 未完成迁移 / cwd 不符）**报错退出**。终审是「终审 + 归档 + 关闭前置条件」——产物归档（本节第 6 步）与 close 前置（[steps/close.md](../steps/close.md)）都以**单活动实现根**为前提；存在双活动根时归档可能只收录了其中一个 checkout 的产物，留下另一个的未归档产物。

### 前置：worktree 验证基线落后检测（worktree 工单）

读取 metadata `active_checkout`（缺失按 [references/worktree_isolation.md §3.7](../references/worktree_isolation.md) 用 `worktree_path` 推导）非 null 时：检测本工单分支是否落后主仓（验证基于过时基线）——

```bash
# 落后检测：结果 > 0 = 落后。⚠️ 勿用 `git merge-base --is-ancestor <worktree_branch> <目标基分支>`
# —— worktree 分支零提交时（icode 从不 commit 的常态）该命令恒返回「是祖先」= 不落后，检测完全失效漏报
git rev-list --count <worktree_branch>..<目标基分支>     # 目标基分支 = 回流 §4 的 master/主分支
```

结果 > 0 → 输出 L1 提示：「线上目标已有变化，先运行 `/icode worktree --merge` 完成全仓冲突预检、安全合并和复检，再重跑 audit」，本轮终审停止，避免基于过时基线出结论。目标基分支未知时同样停止并要求先补齐 `submission_contracts`，不得猜测。

## 前置：patch 配合

> 工单可能已走过 `/icode patch` 追加修改（`{ICODE_OUT_DIR}/08_patch.md` 存在且有 Patch 段，或 `metadata.patch_count > 0`）。本步骤启动时 **Read `08_patch.md`**（不存在则跳过本段，走原流程），按以下规则配合：

1. **追溯矩阵扩展**：计划功能点 → 代码位置映射 = `03_plan_final.md` 功能点 + `08_patch.md` Patch 功能点（补丁功能点标注"补丁来源"），逐一给出代码证据位置
2. **计划 vs 代码差异摘要扩展**（6.1 第7步）：`diff_summary` 的 `text_a`（计划文本）= `03_plan_final.md` + `08_patch.md` 补丁计划合并文本（手动对比降级路径同理）；patch 修改不再显示为"计划外偏离"
3. **§6.7 三视角覆盖补丁**：视角 A（原始需求）核对补丁是否满足用户需求；视角 C（必要性）对补丁新增功能点同样做全工程等价实现检索
4. **重跑保护**：若 `06_audit.md` 已含「补丁记录（patch 追加）」段（之前 patch 追加过），**重跑审计后必须保留该段**——新报告出具后重新追加或合并，不得丢弃（回读需区分主流程结论与补丁演进）
5. **verdict 评估纳入补丁**：终审 verdict 判断把补丁影响纳入（补丁可能改变核心方案有效性，需一并评估）

## 代码新鲜度

**开始前必须重新读取所有代码文件**（基于步骤5结论/记忆写=偷懒=不合规）。步骤 5 的修复已落盘，审计必须基于最新代码。**必须输出 Read 确认行**：`📖 已 Read 代码文件（最新版）：<file1>, <file2>, ...`（无确认行=没读=不合规）。

## 6.1 出具终审报告

1. 检测最新目录，确定 `ICODE_OUT_DIR`
2. 读取 `03_plan_final.md` 和 `.ico_metadata.json` 的 `code_files` 列表 + `code_deviations`（步骤4主动偏离记录，供6.2偏差备忘汇总）
3. 额外读取 `05_deepcheck.md`（若存在）

> **步骤 6 propose_repo_facts 仓库事实候选预审（新增，思考分级前）**（gate `audit.repo_facts`）：调 `mcp__cheap-research__propose_repo_facts` 生成工程仓库事实**候选**——
> - repo_path = `<project_root>`
> - focus = "对外 API / 依赖关系 / README 声明 vs 代码事实"
> - max_files = 10（README / CLAUDE.md / 入口 / 依赖清单 / 公共 API 头文件）
> - 输出 = `{"candidate": true, "facts": [...]}` 候选事实列表（**候选不作数**，主代理必须 Read/rg 实证后才可用于终审）
> - 主代理把候选逐条与代码实证比对，`match=false` 项作为终审重点复核（防止 patch / 实施改了入口忘改 README、声明与代码漂移）
> - **gate trace**：audit 存在受影响仓库（`affected_repo_roots` 非空）→ `audit.repo_facts: eligible=true` 必须 called/cache_hit/degraded_after_attempt/unavailable_before_call（evidence 含 affected_repo_roots）
> - **关键文件全缺**：README / CLAUDE.md / 入口文件全部不存在时记录真实缺失情况，仍保留真实 `affected_repo_roots`；按机器资格和工具实际可用性调用或如实降级，不能将非空仓库改写为空以跳过 gate。必要事实无法核验时保留证据债务。
> - **降级**：cheap-research 不可用 → 走原流程（主代理自审）；写 `[降级-propose_repo_facts 不可用]`。trace 按 [thinking_detail.md](../references/thinking_detail.md)「cheap-research 执行门（gate）流程」区分实际失败与未暴露；未暴露记 `unavailable_before_call/attempted=false/result=unavailable` 及完整 `availability`，不伪造调用。

4. **思考分级（L2：sequential-thinking）**（按 [references/mcp_per_step.md](../references/mcp_per_step.md)「通用前置·分级思考」段执行）：本步骤为 L2，调用 sequential-thinking（3~5 步）。思考职责 = 构建追溯矩阵（计划功能点→代码位置）→ 汇步骤历史 → 规划 6 维度审计策略
5. 输出：`▶ 步骤6 终审开始`
6. **重新读取所有代码文件**
7. **计划vs代码差异摘要**（gate `audit.plan_diff`）：用已读取的 `03_plan_final.md` 内容（步骤2）和代码文件内容（步骤6），调 `mcp__cheap-research__diff_summary(text_a=计划文本, text_b=实现文本, focus="计划vs代码偏离")`，输出差异摘要（偏离项 + 未实现功能点 + 新增功能点，≤500 token）。**gate trace**：audit 存在计划文本与实现 diff → `audit.plan_diff: eligible=true` 必须 called/cache_hit/degraded_after_attempt/unavailable_before_call（evidence 含 plan_source/code_sources）。**降级**（cheap-research 不可用）：主代理手动对比；trace 按 [thinking_detail.md](../references/thinking_detail.md)「cheap-research 执行门（gate）流程」区分实际失败与未暴露，未暴露记 `unavailable_before_call/attempted=false/result=unavailable` 及完整 `availability`，不伪造调用。**结果供 6.1 维度 2「执行精准度」+ 维度 3「方案偏离度」直接引用**。
8. **执行终审**

> **全工单 gate 完整性校验（audit 收尾，不把 MCP 明细塞入 06_audit.md）**：终审前运行
> `python3 tools/lint_mcp_coverage.py {ICODE_OUT_DIR} --json > {ICODE_OUT_DIR}/.mcp_gate_report.json`——
> 若存在 eligible 未履行 gate：**自动串联** → L2 警告并回到对应步骤补执行；**单步 audit** → 报告 blocked/failed gate，**禁止把流程合规性写成通过**。工具真实失败记 `degraded_after_attempt`，未暴露且有完整发现与替代证据记 `unavailable_before_call`；两种合法降级均允许主流程继续，不能冒充工具成功。报告写入 `.mcp_gate_report.json`（辅助文件，不进正式产物）。

### 前置强制执行门（防"复用步骤5结论跳过审计"）

**在写入 06_audit.md 任何内容之前，必须依次完成以下动作。未完成即写产物 = 跳过步骤 = 严重违规。**

1. **Read 所有代码文件**：Read 步骤4 产出的每个代码文件（最新版，不是步骤5 的记忆版），输出 `📖 已 Read 代码文件（最新版）：<file1>, <file2>, ...` 确认行
2. **Read 计划与 metadata**：Read `03_plan_final.md` + `.ico_metadata.json`（`code_files`、`code_deviations`、`fix_tiers`、`limit_refs` 等字段）
3. **Read 步骤5 复检产物**：Read `05_deepcheck.md`（存在时），记录 Reverse/Fixed/Free 已查角度 + 残留风险
4. **独立列出审计角度**：在思考块列出"步骤5 未覆盖/更深层的 N 个角度"（至少 3 个，如架构合理性、跨模块耦合、长期维护性、与工程既有模式一致性等），**不得从步骤5 直接抄角度列表**
5. **构建追溯矩阵草稿**：在思考块列出计划功能点 → 代码位置映射（至少 3 个功能点）

**只有以上 5 步全部完成，才能进入 7 维度评分**。特别注意第 4 条——"步骤5 已查无新问题→步骤6 也无新问题"=跳过审计=不合规，禁止直接复用步骤5 结论。

<a id="audit-dimensions"></a>
### 审核维度（7个，全部覆盖）

1. **实施完整度** — 计划所有功能点 100% 落地，每个功能点必须给出代码证据位置。**三档实施范围核对**（反偷懒第 26 条）：Read `metadata.fix_tiers`（plan 落盘的三档分级）→ A 档必做项全部落地、B 档仅实施 `confirmed_B_fixes` 确认项、C 档未混入；字段缺失视为 null，从 `03_plan_final.md` §4.5 文本读。**测试核对**：Read `metadata.test_cmd`/`test_outcome`/`test_failures`--`test_outcome=pass` 仅强化实际已执行测试范围的完整度证据；`test_outcome=inconclusive`（零用例、全部跳过、报告无效或执行范围未证）不作为通过，列出待验证原因；验收合同要求的测试单元未闭合时不得 `delivery_verdict=verified`；`test_outcome=fail` -> 测试未通过的功能点不算 100% 落地，扣分并记入问题清单（按 6.2 强制修复流程）；`test_outcome=skipped` -> 标注"本工程无测试套件，完整度仅靠静态审查"，不扣分。**TDD 证据核对（Read `metadata.tdd`，缺失视为 `not_assessed`）**：`tdd.status` 达 `green_verified`/`regression_verified` 且 `red.failure_class=expected_assertion` → 有有效 RED，强化"测试先证明能抓住问题、再证明修复有效"的因果证据；`tdd.status` 缺失/`not_assessed` 且工单含行为变更 → 标注"无有效 RED 证据（仅最终测试通过，无法证明测试在修复前确实能识别缺陷）"，**该工单的 `delivery_verdict` 不得标 `verified`**（按下方判定降级）
2. **执行精准度** — 实现与计划一致，偏差处必须指出（文件+行号）
3. **方案偏离度** — 偏离项必须明确列出
4. **代码质量** — 可读性、性能、安全性、**注释完备性**（导出函数/接口/关键分支/数据结构注释是否齐全，对照步骤4 第6条）、**日志覆盖**（关键路径错误返回/状态跳转/外部交互/决策分支/降级重试是否有日志可排查，对照步骤4 第8条）、**优雅度6条**（①复用优先 ②风格对齐 ③调用链模式一致 ④最小侵入 ⑤接口克制 ⑥调用路径选择（架构一致性）——新增跨模块/跨端点调用 grep 工程既有同类调用对齐主导模式，不得绕过已注册路由/接收器直调，同函数内既有同类调用必须一致；对照步骤4 第10条）、**事务性/非事务性步骤分离**（多步骤业务流程须区分**事务性步骤**（主流程结果，失败应失败/回滚）与**非事务性/展示增强步骤**（APP/DP 展示数据上报、底图刷新、通知）——主事务已提交后执行的非事务性步骤，其失败**不得推翻/阻断已提交事务**，降级告警保留事务成功，识别「展示失败→误判整体失败→伪失败」；详见 08_patch 阶段2）、**实现克制**（对照 04_code 第 11 条：新增防御性检查是否有触发路径/计划依据、新增 helper 是否满足既有复用/契约测试/第二消费者三条件；无依据防御或无谓抽象记问题清单，安全关键路径的既有防御不得因"过度防御"被删）
5. **跨文件一致性** — 接口变更全链路同步，上下游数据结构对齐
6. **残留风险** — 已知或潜在问题（按已观测触发路径/计划依据评估；无触发证据的理论边界不列为残留风险，安全关键路径除外）
7. **原始需求收敛**（本次新增·第 7 维度） — 对照 `metadata.requirement`（user 原始需求，逐条拆解）vs 步骤 4 代码 + 步骤 6 报告，**逐条核对 user 原始需求是否被满足**。**遗漏项强制追加为修复任务**（不阻断流程，但记入 `06_audit.md` 问题清单，按 6.2 强制修复流程处理）。

   **数据流闭环**（与 plan 步骤的 limit_refs 字段配合）：
   - **plan 阶段**：plan §3/§4/§6 引用 limit 条目时，写入 metadata `limit_refs` 数组（每条 `{redline_no, source: "main"|"local", title, applied_in: [...]}`）
   - **本步骤（audit §6.7）**：**Read `metadata.limit_refs` 数组**作为对照基线，知道 plan 引用了哪些红线 → 对照实际代码是否真的遵循
   - **未读取后果**：audit 不知道 plan 引用了哪些 limit，无法做"plan 引用 → 实施遵循 → audit 收敛"的完整闭环
   - **空数组处理**（**向后兼容 + 防掩盖**）：`limit_refs` 为空数组或字段缺失时，**先 grep `03_plan_final.md` 是否实际引用 limit**（模式「红线 N」/「红 N」）：
     - 计划**确实引用了** limit 但 `limit_refs` 缺失/不全 → **回补 `limit_refs` 后执行视角 B 实际核对**（不静默跳过），并在报告中标注「plan 引用 limit 但 `limit_refs` 缺失 → 已回补」
     - 计划**确实未引用** limit → 视角 B 跳过（维持原向后兼容行为），仅做视角 A（需求角度）+ 视角 C（必要性角度）对照。**避免在旧工程/无 limit 的工程上输出无意义的"视角 B 通过"**

   **§6.7 三视角对照**：
   - **视角 A（需求角度）**：user 原始需求 vs 实际产物（防"user 想要的没做"）
   - **视角 B（limit 角度）**：plan 引用的 limit vs 实际产物（防"plan 说遵循 limit 但代码违反"）
   - **视角 C（必要性角度，防重复实现）**：实际产物 vs 现有实现（防"实现了不该实现的功能"）——对最终产物的每个新增功能点，按 [references/necessity_check.md](../references/necessity_check.md) 全工程检索等价实现（`rg -in '<需求关键词>'` + Read 命中处行为链），检查新实现是否与现有实现重复（**含"新实现写出来也不会执行到（被已有入口/拦截先返回挡掉）"的情形**——比"功能近似"更确凿的重复）。格式见下方视角 C 表
   - 三视角都通过 → §6.7 收敛；任一未通过 → 走 §6.2 修复流程

   **视角 C 必要性收敛表**：
   ```markdown
   | 功能点 | 现有实现（file:line） | 新实现（file:line） | 关系 | 收敛判定 |
   |--------|---------------------|--------------------|------|---------|
   | 某功能点 | 已有模块入口拦截（src/foo.c:42） | 新增 per-item 门控（src/bar.c:514） | 重复（新实现永不执行） | ❌ 重复实现，追加修复（删除新实现或改为复用） |
   | 某功能点 | 无等价实现（全工程检索无命中） | 新增判断逻辑（src/baz.c:88） | 独立 | ✅ 无重复 |
   ```

   **与 §6.1 实施完整度区分**：
   - §6.1 = **计划角度**对照（计划功能点 → 代码位置）—— 检查"代码做了没"
   - §6.7 = **需求角度**对照（user 原始需求 → 最终产物）—— 检查"user 想要的做了没"

   **与 §6.2 强制修复的关系**：
   - 6.2 修复的是 §6.1-§6.6 发现的问题
   - §6.7 遗漏项**也走 6.2 流程**（强制修复），但优先级：user 原始需求遗漏 > 计划偏差

   **格式**（逐条对照）：
   ```markdown
   | user 原始需求（拆解） | 计划 §X.Y | 步骤 4 代码位置 | §6.1 实施状态 | §6.7 收敛判定 |
   |---------------------|-----------|----------------|--------------|--------------|
   | <需求点 1> | §2.1 / §3.1 | src/foo.c:42 | ✅ 已实现 | ✅ 满足 |
   | <需求点 2> | §2.2 / §3.2 | src/bar.c:88 | ⚠️ 部分实现 | ❌ 边缘 case 未覆盖（追加修复） |
   | <需求点 3> | — | — | — | ❌ 计划遗漏（追加修复） |
   ```

   **实战背景**：icode 多次踩过"计划实现完整但 user 原始需求没满足"的坑——例如某 limit 红线最初只约束"代码层 RAII"，遗漏了"日志必须带原始值（双值日志）"这一 user 关心的需求。§6.7 就是为防止这类"计划角度 OK 但需求角度漏了"的问题。

   **协同关系**：本段是本次新增的 audit 步骤第 7 维度（对照原始需求评估最终产物，追加未完成项为新任务），与现有 6 维度（实施完整度/执行精准度/方案偏离度/代码质量/跨文件一致性/残留风险）形成互补。

   **与 limit 红线协同**：如果本工程有 limit（`~/.claude/icode_data/limits/<id>.md`），§6.7 还要额外核对**实际产物是否与 limit 红线一致**（与 plan §10 #6 + §3/§4/§6 引用契约形成三层验证：plan 引用 → 实施遵循 → audit 收敛）。

### 部署后验证建议（audit 附加输出）

> **目的**：audit 是静态分析，无法实机验证。当检测到静态分析覆盖不到的运行时风险时，输出**部署后验证建议**（非阻断，只给用户预期，不新增步骤、不强制实机流程）。

当 audit 检测到以下情况时，在 `06_audit.md` 输出对应部署后验证建议：

1. **首次激活路径**：plan / deepcheck 涉及的跨层接口在历史日志中**无成功调用记录**（判定见 [references/first_activation_path.md](../references/first_activation_path.md)）→ 建议：「本工单涉及首次激活路径，部署后请跑日志验证确认该接口被成功接受。」
2. **状态机续接**：plan 涉及状态机的**非常规路径**（续接 / 嵌套 / 严格前置守卫）→ 建议：「本工单涉及状态机续接，部署后请确认状态转换链完整。」
3. **多仓库联动**：plan 涉及 **2+ 仓库**的联动修改 → 建议：「本工单涉及 N 个仓库联动，部署时需同时更新所有仓库。」

> 建议仅作提示，不改变评分、不阻断流程；若命中 1+ 条，可在结论处追加一行「部署后验证建议」摘要。

### 执行流程

建立追溯矩阵（逐条对照计划功能点/接口/约束，标记代码对应位置）→ 基于矩阵逐维度评分 → 对照校验项逐条勾对 → 汇总问题清单 → 给结论

### 报告格式

总体评分（百分制）+ 每维度独立评分评语（**每维度必须列 file:line 证据 + 评分理由 ≥2 句实质，不得只概括**）+ 问题汇总清单（含位置、严重程度）+ 结论（通过/有条件通过/不通过）

写入 `{ICODE_OUT_DIR}/06_audit.md`。

参考步骤 5 深检历史，避免重复报告已修复问题。**不得直接复用步骤5结论**（如"步骤5 已查无新问题→步骤6 也无新问题"=偷懒=不合规）。**必须独立深查**：列出步骤5 Free 15 角度之外/更深层的 N 个角度（如架构合理性、跨模块耦合、长期维护性、与工程既有模式一致性等），逐个独立查并给 file:line 证据。

### 反偷懒机制

必须先建立计划-代码追溯矩阵，再逐维度评分。禁止跳过追溯直接写"全部通过"。

**终审发现新问题的范围升级（scope_escalations，反偷懒第 33 条）**：终审发现**计划之外**的新问题/新架构信号（新增持久化协议、全局门控、生命周期语义、跨职责边界组件、新故障模型），拟纳入实施/修复范围的——**不得静默采纳**（终审采纳 ≠ 实施授权），须按 `scope_escalations` 分类并写 metadata：`A_now` 必须给直接复发证据链（无证据回指默认 `B_confirm` 需用户确认，未获确认前不实施）/ `C_follow_up` 进范围外另记 / `refuted` 丢弃。与 review 2.5.6 / deepcheck over-design 复检对齐，统一走 [SKILL.md「可选字段」段](../SKILL.md) `scope_escalations` 定义。

**范围契约核对（scope_contract，O-4 语义冻结）**：Read `metadata.scope_contract`（缺失视为 null＝未冻结，跳过本核对，向后兼容旧工单）与 `metadata.requirement_deltas`（缺失视为 `[]`）：核对**实际代码/验收边界是否超出冻结契约 + 已分流 delta 的并集**——超出且无对应 delta/escalation 记录 = issue（超范围实施）；存在未分流 delta（`classification` 未定 / `needs_user_confirm` 未确认 / `needs_replan` 未重审）→ 6.2 强制修复前先完成分流。终审结论基于更新后的契约，`scope_contract.summary` 若因 delta 改变 → 同步刷新。

<a id="audit-close"></a>
## 6.2 强制修复

1. 读取 `06_audit.md` 中的问题清单
2. 按严重程度排序（高 → 中 → 低）逐个修复
   - 每个问题用 Edit 工具修复，**禁止删除现有注释**
   - 修复后追加记录到 `06_audit.md` 的「修复日志」段
3. 全部修复后做全局编译验证，最多 3 次
   - **最终候选变化时先回流**：若修复改变了受保护源码，按 [execution_model.md](../references/execution_model.md) 的输入漂移规则核对并以 `blocked` 结束旧 audit attempt；再只读检查当前候选及 code/deepcheck 回执的适用性。若当前候选缺少必需回执，先终结全部开放执行，从 `action-policy` 获取当前 revision，按 [control_plane.md §3.1](../references/control_plane.md) 受控返回 review，重新完成 review → merge → code → deepcheck → audit，直至回执适用最终候选。不要仅重跑 audit、改写 hash 或把旧回执当作新审查；没有源码漂移或确有可验证的等价证明时按实际检查结果继续，不无故回流。
4. **核对最终输入**：在判定交付结论和转换 completed 前完成下列回写；若 `03_plan_final.md` 等受保护输入变化，按输入漂移合同结束旧 attempt，重新取得适用审查回执，不能让旧回执覆盖新内容。
5. **回写实现偏差备忘到 `03_plan_final.md`**（不可跳过，详见下方「实现偏差备忘」规范）
6. **worktree 工单归档准备（若 `metadata.active_checkout` 非 null，缺失按 [references/worktree_isolation.md §3.7](../references/worktree_isolation.md) 用 `worktree_path` 推导）**：确定并原子写入 `metadata.archive_path = ~/.claude/icode_data/worktree_archive/<project_id>/<ticket_id>/`，但此时只称“归档目标已准备”，不得称 archive complete。完整复制、manifest/hash 和三 linter roundtrip 统一在 `/icode worktree --close` 的 `close_planned → archived` 阶段完成（详见 [references/worktree_isolation.md](../references/worktree_isolation.md)「产物归档」）。
7. **刷新最终状态与全局索引**：
   - 先按实际证据回填 metadata 的 `verdict` 字段族，并确定本次 `delivery_verdict` 取值；`delivery_verdict` 不先直写 metadata，只作为下一条 `transition --to completed --delivery-verdict ...` 的参数，由状态事务同步落盘。TDD 无有效 RED、target checkout 未参与验证、实机待办或用户自担验证时，均不得把交付结论写成 `verified`，应如实使用 `verification_pending/blocked/not_applicable`。
   - 完成当前 audit attempt 的产物登记与边界检查、成功终结后，`status=completed` 必须经 `python3 tools/icode_control.py transition --dir {ICODE_OUT_DIR} --to completed --delivery-verdict <verdict>`，由完成态门禁校验并写事件；禁止先直写 completed。
   - 状态完成后调用 `python3 tools/icode_control.py index-write --ticket-dir {ICODE_OUT_DIR}` 同步 metadata 镜像字段；若需重置索引独有的 stale 字段，调用 `index-update --ticket-id <id> --set-json '{"stale":false,"stale_reason":null,"stale_checked_commit":null}'`。legacy 工单先 migration，禁止手工直改 index。
   - 索引读写因权限失败时保留错误和真实状态，在交付中明确索引未同步及索引同步债务；不得把已有 `indexed=true` 当作本次同步成功。对 `indexed=false` 且索引无对应条目或只读失败的工单，按拓扑规范核对本地可信根及其余门禁后可继续本地完成；已读到冲突记录仍 fail-closed。权限恢复后用上述原生 `index-write` 受控重试并重新核对，不得直写索引。
   - 方向结论仍遵循：默认 `unknown`；实证有效可标 `verified`；被证伪/回退标 `disproved` 并填写 `verdict_reason/correct_direction`；被替代标 `superseded` 并填写 `superseded_by`。
8. **G3 交付前在线契约检查（worktree 工单，`submission_contracts` 非空时）**：运行 `python3 scripts/submission_guard.py submit-check --metadata "{ICODE_OUT_DIR}/.ico_metadata.json"`，**不传内部 `--merge`**。该模式逐仓 fetch 冻结线上目标并执行只读冲突预检，不改变工作树、index 或本地分支；fetch 失败、契约漂移或冲突 → 总状态 blocked。发现线上领先/分叉时，本轮 audit 停止并提示显式运行 `/icode worktree --merge`，由该命令全仓预检后安全合并和复检，再重跑 audit。任何状态都不自动 commit/push；写 `metadata.submission_audit` 只缓存展示，判定始终实时重跑。
9. 输出交付总结

### 实现偏差备忘（回溯标注，防回读误解）

**目的**：步骤4/5/6 实施过程中，实际实现可能与步骤3定稿计划有实质偏差。若不回溯标注，未来回读 `03_plan_final.md` 时会看到"计划说 A、代码做 B"而误解。本步骤在步骤6终审收敛时，把所有实质偏差汇总回写到 `03_plan_final.md` 末尾，**不改计划正文**（保留计划 vs 代码的对照价值，步骤5逆推复检依赖此差异）。

**偏差来源汇总**（步骤6 统一回写，步骤4/5 不各自回写以免多次改动计划）：
- 步骤4 编码时主动偏离（发现计划不可行而调整）：记录在 `.ico_metadata.json` 的 `code_deviations` 字段（数组）
- 步骤5 逆推复检发现的欠实现/偏离：记录在 `05_deepcheck.md`
- 步骤6 终审的方案偏离度：记录在 `06_audit.md`

**测试期望偏差特别说明**（针对步骤4编码时发现测试期望写错的情况）：
- 步骤4 实际运行后，若发现计划/校验项中的"预期结果"数学不严谨或写错（如 `lcm(46341,46341)→OVERFLOW` 实际 46341²<INT_MAX 不溢出），代码本身正确但测试期望错误
- 这类偏差不是"代码偏离计划"，而是"计划预期 vs 实际行为"差异
- 处理方式：在 06_audit.md 的「修复日志」段独立记录"测试期望偏差"+ 修正后的期望值；同步在 03_plan_final.md 的「实现偏差备忘」用 `### 测试期望偏差-N: {简述}` 子章节记录
- 不计入"代码实质偏差"（代码本身正确），但需留痕防止回读误解

**回溯标注门槛**（只标"实质不一致、回读会误解"的偏差，细节差异不标以免噪音）：
- ✅ 标注：接口签名变更、数据结构变更、功能未实现/换实现方式、关键逻辑分支变更、异常处理策略变更
- ❌ 不标：变量名/注释/格式差异、纯内部实现细节、不影响对外行为的等价改写

**写入格式**：用 Edit **填充步骤3 定稿时预留的 `## 实现偏差备忘（步骤6 终审回写）` 空段**（`03_plan_final.md` 定稿自检时已预留占位标题；若该段已被前次终审填充过，则覆盖更新为最新内容）：

```markdown
## 实现偏差备忘（步骤6 终审回写）

> 本段由 `/icode audit` 步骤6 在终审后回写，记录实际实现与定稿计划的实质偏差。计划正文保持原样不动，本段仅供回读对照，避免"计划说 X、代码做 Y"的误解。

### 偏差-1: {简述}
- **计划说法**：{03_plan_final.md 中的原设计，引用章节/行号}
- **实际实现**：{代码实际做法，引用 file:line}
- **偏差原因**：{为何偏离——计划不可行/发现更优方案/约束变化等}
- **影响评估**：{对外行为是否变化、是否破坏兼容性、是否需告知使用者}

### 偏差-2: ...
```

**无偏差处理**：若汇总后确认无实质偏差，仍必须写入 `## 实现偏差备忘` 章节并注明"本次实施与定稿计划无实质偏差"，作为已回溯的留痕（不得跳过）。

**反偷懒**：禁止以"无偏差"为由跳过本章节；禁止把细节差异堆砌进备忘（抬高回读噪音）；每条偏差必须能回指到计划章节 + 代码行。

## 6.3 最终交付

```text
=== ICode 工作流完成 ===
[✓] 步骤1: 计划拟定 — 完成
[✓] 步骤2: 计划审查 — 完成
[✓] 步骤3: 计划定稿 — 完成
[✓] 步骤4: 编码实施 — 完成
[✓] 步骤5: 三阶段复检 — 总 {deepcheck_total_rounds} 轮
[✓] 步骤6: 终极终审 — 评分{分数}, {结论}
产出目录: {ICODE_OUT_DIR}/
```

> **交付措辞按 delivery_verdict 与数据处置二选一定（防"completed"被误读为"已验证/已恢复"）**：`status=completed` 只表示流程步骤结束，**不自动等价于已验证**。若 `metadata.delivery_verdict = verification_pending`（如 O-6 用户自担验证豁免 / 实机验证待办 / 测试失败未修复），交付总结必须用"已完成代码修改，待实机验证"，**不得写成"已修复/已验证"**；`blocked` → 标注"验证因 <原因> 未完成"；`not_applicable` → 标注"本需求不要求该类验证"。若 plan §4.5 选"仅防复发"（已受影响数据处置 B 档），交付总结必须用"已阻止复发路径，现有数据修复待 <交接>（触发条件：<...>，部署后验证项：<...>）"，**不得写成"当前功能已恢复"**。

> **workflow gate 终审验收门（P1，无完整验收证据不得标 verified）**：终审前运行 `python3 tools/lint_workflow_contract.py {ICODE_OUT_DIR} --step audit-verified --json`——若工单**改变权威状态或实体身份**（`acceptance_contract` 声明生命周期 / `impact_contract.identity_change=true`）且验收矩阵**缺必填单元**（`phases × consumers` 有空 cell）→ `delivery_verdict` **不得标 `verified`**（只能 `verification_pending` / `blocked` / `not_applicable`），并在 6.1 问题清单记"生命周期验收矩阵不完整"。只验证直接查询不能标完成（lint 阻断）。终审报告须能解释每项结论对应的**合同字段 + 验证证据**（见 [SKILL.md「工作流硬门禁」](../SKILL.md)）。

## 环境能力与现场登记对账

终审交付前读取 [环境诊断与现场登记](../references/environment_diagnostics.md)，运行 `python3 tools/icode_delivery.py --dir {ICODE_OUT_DIR}`，在摘要中展示 `environment_observations` 的 thinking/MCP 降级、未记录或不可读状态。原始原因只在本地 trace 核对，给出 `python3 tools/mcp_doctor.py --json` 和对应修复/重载动作（受管条目可显式使用 `--fix`，写前备份）；不以统计代替已有严格门禁，不降低 verified 门槛。

逐个对照本轮实际执行的构建、部署、监听、测试与 verification run/事件；缺登记、设备/制品/时间窗或原始证据的项目明确列为待办，不能用 HANDOFF 的文字成功抵消债务。后续轮次保留既有产物及摘要，沿现有 patch/verify 入口登记；完成和关闭的区别按共享参考执行。

## 6.4 交付报告提示

步骤6 完成后，提示用户：`▶ 步骤6 终审完成。可选：运行 /icode readme 生成交付报告 + 跨领域简报（两份）`

> 交付报告（原 6.4 文档化）已拆为独立步骤7 `/icode readme`，用户按需手动触发。步骤6 不再自动生成报告。详见 [07_readme.md](07_readme.md)。

### 6.4 worktree 回流提醒（worktree 工单完成时）

读取 metadata `active_checkout`（缺失按 [references/worktree_isolation.md §3.7](../references/worktree_isolation.md) 用 `worktree_path` 推导）字段：**非 null**（本工单在 worktree 内完成）→ 交付总结后追加以下提醒（未进 worktree 的工单跳过本段）：

```
▶ worktree 回流提醒：本工单改动仍在 worktree（icode 不 commit），请按二选一方案手动回流——
  ①（推荐）在 worktree 内审阅改动后自行 commit → 主仓 switch 目标分支 → git merge icode/<ticket-slug>（或 PR）
           → git worktree remove <worktree路径> → git branch -d icode/<ticket-slug>（先 remove 再删分支！）
  ②（不提交）手动带出 worktree 内改动 → 确认已保存后 git worktree remove --force <worktree路径>
  📋 G3 交付前契约检查（本终审步骤8 以只读模式运行）：逐仓在线目标与冲突预检见终审交付总结——
     提交目标来自 submission_contracts（super + 子仓一视同仁），unverified/blocked 时不给出普通 git push 指令；
     需主动合入线上最新代码时运行 /icode worktree --merge（全仓预检后安全 merge，绝不自动 commit/push）。
  ⚠️ 未回流前勿删 worktree：未提交改动时 git worktree remove 失败是保护（不是故障）。
  ⚠️ 回流前产物留档：交付报告与全部产物都在 worktree 内，remove 后随之消失，需留档先复制出来。
  ⚠️ 若有业务子仓隔离（metadata.sub_worktrees 非空）：先由用户在每个子仓隔离 checkout 内手动 commit + merge 回原子仓（ICODE 不代执 commit，子仓与 super 一视同仁），
     再 git -C <原子仓> worktree remove <子仓隔离路径>，最后才 remove super-worktree（见 worktree_isolation「⑤ 业务子仓隔离」）。
  ⚠️ 已提交后的标准收敛：若你已把改动 commit/push/merge 到权威分支，可用 /icode worktree --close 走标准关闭流程
     （在线证据核验 → 状态置 submitted → 安全清理 checkout → 记录 submitted_baseline，见 steps/close.md）——
     比手工逐步 remove 更安全：不删未提交唯一代码、不删未归档唯一产物、幂等可重跑。
  完整指引见 [references/worktree_isolation.md](../references/worktree_isolation.md) §4。
```

### 6.4 worktree 空间自查（每工单收尾例行提示）

防僵尸 worktree 堆积（每忘清一个 ≈ 一份完整源码 + 独立构建产物，C++ 工程磁盘近似翻 N 倍）。附命令：

```bash
git worktree list                                          # 看所有 worktree 与分支（首行是主仓自身）
git worktree list --porcelain | grep -c '^worktree '       # 数量；实际额外 worktree 数 = 计数 − 1（勿把主仓算进去）
du -sh <各 worktree 路径>                                  # 空间占用
```

提醒：「做完即 remove，勿堆积僵尸 worktree；`git worktree prune` 对目录仍在的僵尸无效（只清目录已删的残留），真正清理只能 `git worktree remove <path>`」。

## 补丁记录（/icode patch 追加）

> 本段**不是**步骤6 的正文内容，而是后续 `/icode patch` 调用时**运行时追加**的说明——供回读区分主流程结论与补丁演进：

- `/icode patch` 完成后，在本文件**末尾追加** `## 补丁记录（patch 追加）` 段（含 Patch N 摘要 + 终审结论是否需要修正；终审结论被补丁改变时**明确标注"原结论已过时，以补丁为准"**）
- **不覆盖原正文**——6.1 终审报告 / 6.2 修复 / 实现偏差备忘保持原样，补丁影响单独成段
- 追加式演进：多次 patch 多次追加，每段带 Patch N 编号，回读即得完整演进链
- 补丁的完整记录（增量计划/实施/验证）在 `08_patch.md` 的对应 Patch N 段，本段仅摘要
- **追问补充行**（与「patch 会话语义」配套）：同一 Patch N 内用户追问导致**代码修改或结论变化**时，在原补丁记录段内追加一行 `- Patch N 追问补充：<变化摘要>`（不新增段、不改原行）——与 `08_patch.md` 的「追问补充」小节对应；纯补充信息不改变结论 → 不追加

<a id="audit-completion"></a>
## 完成前自检（必须填，未填项标 ❌=不合规）

- □ 输出了 `📖 已 Read` 确认行（列出实际 Read 的代码文件）
- □ **产物集完整性机器终检通过**（防"过程文档缺件但 audit 照常放行"）：写 `06_audit.md` 结论前运行下方「产物集完整性终检」命令，任何产物缺失 / `status` 词表外 / `code_files` 为空均标 **L2 记入问题清单**（缺失产物 = 上游步骤漏产出，按 6.2 强制修复流程补齐，**不得以"内容已讨论过"豁免文件缺失**）
- □ 未复用步骤5结论，独立列了"步骤5未覆盖/更深层角度"并逐个查
- □ 7 维度每维度有 file:line 证据 + 评分理由 ≥2 句实质（含 §6.7 原始需求收敛）
- □ 测试结果已核对（§6.1 测试核对：`test_outcome` 值 + 失败项是否记入问题清单）
- □ 无"无新问题""整体通过"等空泛结论（每条结论有具体证据）
- □ 终审时确认了 verdict（默认 `unknown` 不阻塞流程；标注 `verified`/`disproved`/`superseded` 时回填 `verdict_reason`/`correct_direction`/`verdict_source`/`verdict_at`；经原生入口同步索引，失败则如实记录索引同步债务）
- □ workflow gate 验收门已跑（`lint_workflow_contract.py --step audit-verified`）：涉及生命周期/身份变化且矩阵缺单元时，`delivery_verdict` 未标 `verified`；`verified` 前提 = 矩阵无空 cell + `tdd` 有有效 RED（若有行为变更）

### 产物集完整性终检（完成前自检的机器命令）

> **落点约束**：终检的代码/Git 证据必须在**本工单 `active_checkout.path`** 内取；普通 worktree 的产物也在该 checkout。**reopen 工单**则从 `.active_ticket.json` 取 `artifact_root/control_root`，产物终检和回写在归档根，代码终检在 active checkout；两根任一身份不符都不得交付。

```bash
python3 tools/icode_control.py check-outputs --dir {ICODE_OUT_DIR} --step audit
```

该只读命令复用控制面步骤端口与[审查证据合同](../references/inspection_evidence.md)，检查主产物、code_files实际存在、新审查运行manifest、首轮及所有非clean轮详细JSON/计数/摘要/来源回执、覆盖声明。缺件或不一致退出非0，走6.2修复/真实复检；不得另写一套Python统计判断。历史已完成旧合同缺新增manifest/coverage端口时标 `historical_evidence_untracked`，仍需原首轮结构化JSON；缺基础JSON则终检失败，不补造当时回执；需要新合规结论则重新review/复检。机器检查通过不代表人工读懂代码或实机通过。


## 6.5 schema 状态汇总（自动写入，可缺省）

> **自动写入，非交互**：本段由步骤 6 启动时自动读取 `.ico_metadata.json.template_version` + `migration_log` 数组输出；不阻塞流程、不询问用户；缺字段零退化（视为 v0 / 0 条迁移）。

**触发位置**：步骤 6 启动时（前置校验之后，「6.1 出具终审报告」之前），自动追加本段到 `06_audit.md` 末尾。

**输出模板**（按字段可缺省）：

```markdown
## schema 状态汇总

- 当前 schema 版本: {template_version | "v0（待迁移）" | "未知（field 缺失）"}
- schema 迁移次数: {len(migration_log) | 0 | "未知"}
- 最近一次迁移: {migration_log[-1].at | "无"}
- 涉及产物文件: {migration_log[*].files 聚合去重 | "无"}
- 字段缺失兼容: 旧工单缺 `template_version` / `migration_log` 时视为 v0 / []，不报错
```

**字段缺失行为**（明确写明，便于审计追溯）：

| metadata 字段 | 实际值 | 终端输出 |
|--------------|--------|----------|
| `template_version` | `"v1.1"` | "当前 schema 版本: v1.1" |
| `template_version` | 缺失或 `null` | "当前 schema 版本: 未知（field 缺失）" |
| `template_version` | `"v0"`（极老工单） | "当前 schema 版本: v0（待迁移）" |
| `migration_log` | 数组长度 3 | "schema 迁移次数: 3" |
| `migration_log` | 缺失或 `null` | "schema 迁移次数: 0" |
| `migration_log[-1].at` | `"2026-07-25T12:34:56"` | "最近一次迁移: 2026-07-25 12:34:56"（取前 19 字符，去 T） |
| `migration_log[-1].at` | 缺失 | "最近一次迁移: 无" |
| `migration_log[*].files` | 数组聚合 | "涉及产物文件: 01_plan.md, 03_plan_final.md, 05_deepcheck.md"（去重 + 排序） |

**反偷懒**：

- **禁止无字段硬编**：缺 `template_version` 时必须明确标"未知"而非盲目写"v1.1"（误标会让 audit 误以为已迁移）
- **禁止忽略 migration_log 长度**：0 与 1 与 3 是不同信号，必须如实输出数字
- **禁止 try/except 静默**：Read JSON 失败时输出"[schema 读取失败-原因 X]"，绝不含糊
- **禁止与其他段合并**：本段独立 H2 标题，便于将来 grep 工具检索"## schema 状态汇总"

**自动化要求**：实现可用 Bash + python 一行（例如 `python3 -c "import pathlib,sys; sys.path.insert(0,'{ICODE_SKILL_ROOT}/tools'); import icode_control as ctl; d=ctl.read_metadata_readonly(pathlib.Path(sys.argv[1]).parent); ..."` 嵌入式调用，参数为 metadata 文件路径；技能根按 [SKILL.md「票据逻辑读取约定」](../SKILL.md) 先解析）；仅展示格式生成失败可降级为手工填写模板 + 标 `[未自动化]`。pending / 坏引用 / 逻辑读取失败必须停止，不能手工填空值继续资格判断。
## 决策锚点（步骤6 完成后写）

步骤6 终审后，若 `metadata.anchors_enabled != false`，最终刷新 `.decision_anchors.json`：刷新 `deviations` + `open_risks`（终审汇总）。详见 [references/decision_anchors.md](../references/decision_anchors.md)。

## MCP 推荐（强证据二元化）
| MCP | 推荐级别 | 用途 |
|-----|----------|------|
| vision-bridge | 🟢* | UI 截图分析--用户给图时 |
| **cheap-research** | 🟢* | **降本**：propose_repo_facts（gate `audit.repo_facts`，仓库事实候选预审，须实证）+ diff_summary（gate `audit.plan_diff`，计划vs代码差异摘要）。其余（fill_template 6.4 交付报告提示+偏差备忘 / summarize schema 状态汇总）可作可选增强，非强证据场景不评估。不接管决策：6.1 终审裁决/6.2 强制修复走主会话 |
| playwright | 🟢* | 真实 UI 验证（截图、交互）--前端工程时 |
| memory | ⚪ | 本步骤不推荐 |
| context7 | ⚪ | 本步骤不推荐 |

**强制约束**：🟢/🟢*/⚪ 语义 + 双保险机制（执行步骤内嵌 + thinking_core gate）详见 [SKILL.md「MCP 调用覆盖强制化」](../SKILL.md) + [references/mcp_per_step.md「双保险机制」](../references/mcp_per_step.md)；本步骤表内的 🟢/🟢* 标注按上方真源判定。
