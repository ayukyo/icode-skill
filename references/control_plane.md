# 控制面契约（工单 schema v3 / vNext）

> 本文件是工单控制面的**共享契约真源**：各步骤文档只在状态写回点引用一句话，规则细节全部收拢于此。
> 机器真源三件套：状态机与门禁分级 = `mcp/workflow-gate/gates.json`「state_machine」段；数据契约 = `schemas/ticket-metadata.schema.json`（v3）/`ticket-event.schema.json`/`ticket-index.schema.json`；执行器 = `tools/icode_control.py`（stdlib 零依赖）。

严格原始证据、串口 claim 和受保护阶段计划属于条件控制合同，完整规则统一见 [串口、证据与阶段验收](serial_evidence_stages.md)。`extensions.stage_program/stage_binding` 及确认记录不能经普通 metadata/event 写入；阶段守卫附加到既有入口，不改变普通工单 status 词表或建立第二数据库。

## 1. vNext 判定与 legacy 适配

- **vNext 工单**：还原后的逻辑 metadata 顶层含 `"schema_version": 3`。新工单一律出生即 vNext，并绑定风险策略 `policy_version=2`；`create` 不能请求策略 1 或用缺版本进入历史兼容分支。无策略版本 / 版本 1 的兼容仅适用于已存在的历史工单。
- **legacy 工单**：无 schema_version 字段的历史工单。控制面对其**只读适配**：`validate` 以宽松模式报告（不阻断只读审计），`transition/event/close-phase/index-write/snapshot` 拒绝变更（exit 3），提示先迁移。
- **迁移**：`python3 tools/icode_control.py migration --dir <out_dir>` 先 dry-run 出三分类报告（auto / needs_human / unmigratable），`--apply` 仅在 needs_human 为空时执行（备份 `.pre-v3.bak` + 追加 `migration_applied` 事件）。**禁止把 legacy 工单静默伪装成 vNext 合规工单**——needs_human 非空必须人工修正后迁移。
- **vNext metadata 核心字段禁止任意新增顶层 key**；专用/实验字段一律进 `extensions.<namespace>`（如 `extensions.agent`、`extensions.experimental`）。违例由 validate 的 `metadata_schema` 门禁报告。

### 1.1 物理 storage v2 与只读逻辑对象

新建工单使用闭集物理外壳 `{"storage_version":2,"kind":"metadata","value":完整逻辑对象}`；事件行及事务文件对应 `kind="event" / "transaction"`。逻辑 metadata schema=3、candidate=1、event=1、事务=1 及全部既有 ID / hash 算法保持不变，hash 依据还原后的完整对象计算，不能针对外壳或 ref 计算。下方与共享模板列出的字段均指逻辑对象，不能直接对磁盘顶层做字段判断。

codec 仅替换完整候选 snapshot 的 `manifest/index_manifest/untracked_manifest` 数组槽。引用是内容摘要；首次定义写入工单目录内的内容寻址侧库 `.ico_storage/definitions/<kind>/<sha256>.json`，事件行、journal 与 metadata 只保留引用，因此大仓的首个 `ticket_created` 事件不再内联整份 manifest。侧库是工单控制文件的一部分，随工单目录复制/归档/备份，不能单独剥离；每次读取都按内容摘要复验，损坏或缺失必须失败。定义不从别票、索引、外部路径、pending journal 或 metadata 自报内容获取；坏引用、未知外壳版本和损坏事件链必须失败，不能当 legacy 空值继续。没有 blob 库、额外权威索引或后台服务。历史 inline 文件保持可读（解码优先用已提交定义，缺失时才查侧库），不批量迁移或重写旧事件前缀。旧版 ICODE（不认识侧库）读取新工单会因引用无法解析而 fail-closed，禁止用旧版对新工单写回。

可执行字段检查统一按 [SKILL.md「票据逻辑读取约定」](../SKILL.md) 从**实际加载技能根**的 `tools` 导入 `icode_control`，调用 `read_metadata_readonly(out_dir)`。该 adapter 在读前 / 读后拒绝 pending，不写、不建锁、不恢复；中央 writer 内部 `load_metadata` 不能作为只读资格判定的替代。现有专用 CLI 继续使用，不另建 metadata dump CLI。index、active pointer、crosscheck 容器等独立 JSON 不套用票据外壳；原始 `Read` 仍可独立读取物理证据，不能把展开再序列化的内容冒充原始字节。

受控 writer 保留原事务顺序：先把新定义原子写入侧库 → journal（只引用）→ metadata（只引用）→ append 事件 → 同事务内 compact metadata（正常路径写入时已是引用形态，此步通常无实际写入）→ 删除 journal。事务回滚可能留下未被引用的侧文件，它们是内容寻址的孤儿、不影响校验，可离线清理。恢复只由既有持锁 writer 入口执行；归档必须包含本地完整 ledger 与 `.ico_storage/` 侧库以便自给还原（侧文件逐文件列入归档 manifest，不受顶层 2 MiB 小文件限制），原事件字节与归档 manifest 的原字节校验继续保留。物理减重不改变业务门禁，也不构成 LLM 加速或实机验收的证据。

## 2. 工单身份解析

| 场景 | 方式 | 行为 |
|---|---|---|
| 常规步骤（读/交互） | 现行「检测最新目录」 | 保持不变 |
| **变更类命令**（close / 索引写入等） | `resolve-ticket --ticket <ticket_id> --workspace <工程根>` | 扫描 `.icode_output` 命中 1 个目录 → 解析；0 个 → 全局索引兜底；**>1 个 → 拒绝猜测（exit 4，输出候选清单）** |
| 索引兜底失败 | — | 报 path_gone / ticket_id 不一致，提示用 `/icode list` 定位归档 |
| 只读便利 | `resolve-ticket --latest --workspace <工程根>` | 输出带 warning：变更类命令须显式解析 |

新工单必须先确定非空 `ticket_id`，再用 `create`原子写入 metadata 和 `ticket_created` 事件：

```bash
python3 tools/icode_control.py create --dir <out_dir> --ticket-id <id> \
  --requirement '<原始需求>' --birth <init|plan|log|debug-init|debug-log> \
  --metadata-json '<其他已登记字段对象>' --request-id <key>
```

`create` 必须是新工单空目录中的第一项写操作，并校验标准目录形状、normal/debug 域匹配及目录所有权。`--metadata-json` 不得注入 identity/status/completed_steps/indexed/delivery/verification/close 等控制字段。`plan/log` 出生时分别记为 `init_in_progress/log_in_progress`，产物与门禁完成后再经 `transition` 到完成态；禁止把 `plan_done/log_done` 伪装成出生态跳过门禁。

本地 UI 的“新建工单”走组合入口 `create-next --workspace <可信工程根> --requirement <需求> --request-id <幂等键>`。它在索引锁与工程序列锁内计算 `max(N)+1`，按工程名冲突规则生成 ticket ID，以 `birth=plan` 调用同一出生逻辑并立即通过 `index-write` 登记。浏览器只提交不透明 project ID；workspace 由服务端目录册解析。若出生后索引写入中断，相同 request ID 会找回该未完成出生并只补齐索引，不再分配第二张工单。

### 2.1 外置控制根的一次性执行根绑定

Git 工程出生可用可重复的 `create --exclude <相对路径>` 显式声明本轮未参与实现和构建的内容，例如已确认改用外部 SDK 时未使用的内置 SDK 子模块。排除必须有用户授权；默认仍完整采集，不能为绕过实际使用源码的检查而排除。路径与 code_files 重叠、越界或排除整个工程均沿既有候选校验拒绝；声明写入出生 metadata、候选与事件，阶段出生重放也绑定该输入。非 Git 出生不接受无法绑定的排除项。

可信宿主拥有与工单控制根分离的代码目录时，先正常 `create`，再调用：

```bash
python3 tools/icode_control.py bind-execution-root --dir <out_dir> \
  --ticket-id <id> --execution-root <规范绝对代码目录> --request-id <key>
```

该命令保留 `ticket_id/project_path/out_dir` 存储及索引身份，仅设置受保护的 `execution_binding`；`create --metadata-json` 和普通 `metadata-update` 均禁止注入或改写它。绑定只能发生一次：工单不得处于关闭流程，不能有未结束的 step、operation 或 agent，也不能有 `active_checkout` 或活动 `checkout_history`。无配对 ID 的旧 start 不能证明已结束，同样阻止首次绑定。非活动 checkout 历史保留。

绑定记录固定版本 `1`、规范绝对路径，以及从文件系统根到代码目录的逐级 `path/device/inode`，最多 256 层。每级必须是可识别身份的真实目录，拒绝 symlink、Windows reparse point、缺失目录、非规范路径和身份不可用；控制根与代码根互不包含。两个执行根入口及其现有源码端口消费者每次都重新核对全部目录身份，祖先或末级目录被替换即拒绝。未绑定的旧工单保持原执行根逻辑，Git inspection 身份逻辑不变。

绑定通过原事务写入 `metadata_updated`，事件 payload 必须恰好有四个字段：`execution_root_binding: 1`、`set: {execution_binding: ...}`、`append: {}` 和事务添加的 `metadata_hash_after`。后者必须是 64 位小写十六进制字符串，缺失或非法不能被后续事件的合法 hash 掩盖；actor 固定 `icode`，request ID 必填。精确同键同对象重放返回原 `event_id` 与 `already_applied`，不追加事件、不授予新的执行许可；即使随后有开放执行，也可返回旧回执。换键重绑或换根均拒绝。

事件归约离线检查绑定标记、唯一性、绑定时静止状态、后续 checkout 冲突及 metadata 镜像，不访问原代码目录。因此目录消失后仍可读取 `trace` 和验证事件链。该一致性仅证明记录自洽，不能认证可信宿主或当时操作系统状态，也不构成操作系统沙箱；已绑定工单不能通过 checkout reopen 更换根。

## 3. 状态流转（transition 强制）

> **Crosscheck 例外**：`/icode crosscheck` 不是 ticket-scoped 状态步骤。它只用 `resolve-ticket` 做身份解析，随后由 `tools/icode_crosscheck.py` 写项目 `.icode_output/.crosscheck/`；不得调用 transition/event/index/metadata writer，也不创建 metadata。完整边界见 [crosscheck_mode.md](crosscheck_mode.md)。

- **每个状态写回点必须经**：`python3 tools/icode_control.py transition --dir <out_dir> --to <status>`，**禁止绕过直写 metadata.status**。validate 会比对 `metadata.status` 与最后一条 `state_changed` 事件，不一致报 `status_event_consistency`。
- 状态机真源见 gates.json `state_machine.transitions`（含重入：`*_done → 同步 *_in_progress` 允许，跨步跳跃拒绝）。
- **fail-closed 门禁分级**：
  - to **完成态**（`log_done/plan_done/review_done/plan_finalized/code_done/deepcheck_done/completed`）→ 依次运行三个 gate linter（vNext 一律 `--strict`），任一失败**状态不前移**，错误含 gate_id/期望/实际/修复入口。
  - to **进行态**（`*_in_progress`）→ 不跑完成态 linter；已启用阶段计划的实施态仍须通过[阶段守卫](serial_evidence_stages.md#5-阶段报告与用户确认)。
  - debug 孪生工单（`metadata.debug=true`）走 `.debug` 隔离域，不跑通用门禁。
- **completed 强制显式交付结论**：`--delivery-verdict ∈ {verified, verification_pending, blocked, not_applicable}`。宿主验证通过不得自动映射为 verified（交付证据分层）。
- **幂等**：`--request-id <幂等键>`——同键同操作的重放返回「已应用」摘要（exit 0）；同键改变操作或 payload 报 `idempotency_conflict`，不猜测。
- `--skip-gates` 只在显式 `ICODE_CONTROL_TEST_MODE=1` 时生效，生产命令携带该参数会 fail-closed。

### 3.1 尚未接受工单的受控返回审查

对 `plan_finalized/code_in_progress/code_done/deepcheck_in_progress/deepcheck_done`，先真实终结全部步骤、operation 和 agent，再从 `action-policy` 取得当前 revision，通过原状态事务返回：

```text
icode_control.py transition --dir <工单> --to review_in_progress --expected-revision <token> --reason <明确原因> --request-id <唯一请求>
```

该入口要求工单未关闭、阶段未接受、工程根与阶段守卫有效且执行静止；缺配对ID的历史执行也不视为静止。预览过期、并发变化和同键不同内容拒绝。原事件、审查、失败、候选及验证原件保留；状态事务清除步骤2–6的当前完成投影、重置轮次并将交付结论置为 `verification_pending`，不删除历史或自动授予验收。

必须先返回再启动新的真实review，首轮不能沿用旧origin；直接底层 `step review start` 不能跳过返回。之后按review→merge→code→deepcheck→audit重新完成必要流程，恢复前的完成回执不能推进新的完成态。无变化的构建/测试原件仅在来源、候选、合同和制品仍满足验证规则时引用，不能称为重新执行，也不能重签原运行。正常早期审查及历史completed重新审查行为保持；严格过期检查不放宽。

UI/host在登记自己的agent之前执行同一受控事务，再重新读取动作策略；否则开放agent会正确阻止返回。原始用户请求已经明确要求恢复时复用该授权，不重复询问同一意图。此入口不增加部署、刷写、Git提交或推送授权。

## 4. 事件链（.ico_events.jsonl）

- 每工单一本哈希链日志：`previous_event_hash` = 上一行 `event_hash`，首事件前驱为全 0；`event_hash` = sha256(去 hash 字段 canonical JSON)。validate 校验整链（断链/篡改报 `event_chain`）。
- 事件类型（schema 枚举）：`ticket_created` / `step_started` / `step_finished` / `artifact_written` / `gate_checked` / `operation_started` / `operation_finished` / `state_changed` / `metadata_updated` / `verification_recorded` / `snapshot_written` / `close_phase` / `ticket_reopened` / `requirement_delta` / `agent_spawned` / `agent_result` / `doc_module_status` / `index_updated` / `migration_applied` / `idempotent_hit` / `external_note`。
- 追加：`python3 tools/icode_control.py event --dir <out_dir> --type <type> [--payload '<json>'] [--request-id <key>]`。该通用入口只接受业务审计事实；所有 step/gate/artifact/operation 事件及原有控制事件均由专用命令独占，通用 event 一律拒绝伪造。
- 事件是**追加式审计事实**，不是状态本身；状态以 metadata.status + 最后一条 state_changed 事件为准。

### 4.0 Agent 生命周期

模型或子代理调用必须在发起前执行 `record-agent-spawn`，结束后执行 `record-agent-result`。两者原子维护 `extensions.agent.spawns` 与 `agent_spawned/agent_result` 事件；通用 `event` 和 `metadata-update` 均不得伪造或改写该字段。

- spawn 前必填任务范围、预期产物、证据边界、加入条件、backend、model、capabilities 和 request id。
- capabilities 只能使用 `text/image/tools/reasoning` 且必须包含 `text`；同一工单最多三个开放 spawn。
- result 必须包含终态、采用结论、原因、证据引用和结果摘要；完整模型正文不进入事件链，只保存 SHA-256。
- `timed_out/stopped/failed` 只能 `adopted=no`。
- 同 request 同 payload 幂等；已存在 spawn 不能作为“模型尚未调用”的证明，Runtime 必须拒绝自动重放收费调用。
- Agent Runtime 是可选执行层，见 [agent_runtime/README.md](../agent_runtime/README.md)。既有 Codex/Claude Code 主会话和 `icode_control.py` 不依赖模型 SDK。
- 可选 UI 只经 Runtime 调用本命令，固定 loopback、启动时冻结 ticket 根；浏览器不得直接读取或写入 metadata/事件文件。

### 4.1 可恢复执行模型

`gates.json.execution_model` 是步骤端口、Reactive 边界、动作类别和失败策略的机器真源；完整顺序、命令和降级边界见 [execution_model.md](execution_model.md)。受控入口：

- `step`：开始时校验 inputs 并冻结 protected 摘要；边界 `check` 发现漂移即返回 route；成功 `finish` 强制 required checks + outputs。
- `artifact`：只允许记录命中该 step outputs 合同的真实文件及 sha256；`--paths-json` 批量逐成员仍各自校验端口与 hash，任一成员不合规整批拒绝且不写事件。
- `closeout`：同一 attempt 的机械收尾组合入口（可选产物登记 → before_transition 复检 → finish → 可选 transition）。各阶段仍逐条调用原命令、各自持锁与写事务，不合并也不跳过任何门禁；`transition` 仅在显式给出 `--transition-to` 时执行。
- `compact`：存量 legacy 工单的物理减重（内联 metadata → 物理外壳 v2），默认 dry-run，`--apply` 才写。写入前后逻辑对象与 `metadata_hash` 必须完全相同（写前往返校验 + 写后重读校验），首次写入前备份为 `.ico_metadata.json.pre-compact.bak`；已有待恢复事务时拒绝。它只改物理表示，不是业务事件，也不推进任何状态。**取舍**：v2 工单每次读取都要解码完整事件账本，因此只有 metadata 明显大于 `event_bytes` 时才净收益；报告里两者都给；账本不小于 metadata 时 `--apply` 直接拒绝（`compact_ledger_dominates`），实测确认收益后才带 `--force`。
- `operation`：记录长动作 start/finish；有副作用动作缺终结回执时禁止再次 start 和推进完成态。
- `policy`：只读计算 retry/fallback/block 决策；只有 read-only + retryable transport 可能 `auto_retry=true`。
- `trace`：只读合成 step/gate/artifact/operation/state 时间线和开放 attempt。

兼容规则：新建工单的 ticket_created 事件含 `execution_contract_version=1`，完成态强制 start/finish 与当前产物回执，不能以缺 start 进入兼容分支；版本写在不可变出生事件中。旧出生/迁移工单仅在已 start 后要求回执，不追溯补造历史。`close_state` 非空后仍冻结普通执行事件，关闭/重开只走专用生命周期事件。

### 4.2 普通 metadata 单一 writer

- 已登记业务字段统一调用 `python3 tools/icode_control.py metadata-update --dir <out_dir> [--set-json '<object>'] [--append-json '<field-to-array>'] [--request-id <key>]`；数组追加必须用 `--append-json`，避免读旧数组后覆盖并发增量。
- `status/completed_steps/delivery_verdict`、`claims`、`verification_runs`、`close_state`、`indexed` 等控制字段分别由 `transition`、`record-claim`、`record-verification`、`close-phase`、`index-write` 独占，`metadata-update` 拒绝改写；未登记顶层字段拒绝，实验数据放 `extensions.<namespace>`。
- 每次 metadata 事务事件自动记录整个写后对象的 `metadata_hash_after`。`validate` 比对当前 metadata 与最近一次受控写 hash，因此即使只绕过工具直写一个非状态字段也会 fail-closed。旧事件链没有该字段时保持可读兼容，下一次受控写后开始强校验。
- 进入关闭流程后只允许经该命令更新拓扑、提交、迁移、归档账本字段；`archived` 后只能写归档 `control_root`；`closed` 后只允许专用 `reopen` 解冻。

## 5. 全局索引单一 writer

- 索引写入唯一入口：`python3 tools/icode_control.py index-write --ticket-dir <out_dir>`（写前重读合并 → 整文件 schema 校验 → 临时文件+fsync+原子 rename → 写后唯一性验证）。**禁止任何步骤直接改 index.json**。
- 检索命中、stale 等只存在于索引的字段经 `index-update --ticket-id <id> [--increment-hit] [--set-json '<json>']` 更新；`ticket_id/project_path/out_dir` 三元组禁止由该命令改写。
- 防线：锁覆盖整个读-合并-写窗口；同一**精确编号** `out_dir` 不同 `ticket_id` 拒绝写入；同 ticket_id 合并时保留未知扩展字段；debug 孪生拒绝入索引；成功后原子写 `metadata.indexed=true` + `index_updated` 事件。`archived` 交接后允许以 `archive_path` 作 `--ticket-dir`，但必须已有唯一原索引条目，writer 保留原 `project_path/out_dir` 身份三元组。
- 索引采用混合代际契约：无 `control_schema_version` 的 legacy 条目只做最小可读校验，避免旧 `.icode_output` 粗粒度路径、旧枚举或旧字段类型让所有新工单被连坐；新写或同 ticket 接管的条目固定 `control_schema_version=3`，其 `out_dir` 必须是编号相对路径，status/verdict/delivery_verdict 等字段严格校验。同 ticket 接管时，已登记字段由 metadata 重新投影，未知扩展字段保留。根 `version` 的 legacy 数字字符串可读，成功写入后规范化为整数 `1`。
- `validate` 默认核对 `~/.claude/icode_data/index.json`；测试或离线审计必须用 `--index <path>` 显式绑定同一索引，避免读到另一套全局状态。

## 6. 关闭分阶段（close_state）

- 阶段序列（gates.json `state_machine.close_phases`）：`close_planned → archived → roots_verified → checkouts_removed → branches_removed → closed`。
- 任一 `close_state` 非空后，普通 `transition`、通用 `event`、`step/artifact/operation`、`record-verification` 和会追加事件的 `snapshot` 均冻结；只读 `snapshot --verify`/`trace` 仍允许。唯一恢复例外是：`close_state=close_planned`、归档与 checkout 删除均尚未发生，且归档门禁发现“已有验证证据未登记”时，可用 `record-verification --close-repair --request-id <幂等键>` 补录已经取得的证据。该入口不能用于模拟证据、启动新验证或其它关闭阶段。不得在关闭流程中并行重开 review/code。关闭后修改必须先按 `/icode worktree --reopen` 建立新的活动 checkout。
- 记录：`python3 tools/icode_control.py close-phase --dir <out_dir> --phase <phase>`；仅 `status=completed` 且事件链有完成证据时可用；每阶段**幂等**，**禁止跨阶段跳转**。
- `archived` 前：先把必需小型控制产物复制到 `archive_path`，再运行 `archive-manifest --dir <out_dir> --archive-dir <archive_path> --write`。工具比对源/归档 hash，对顶层大文件留指针+hash，并复跑三类 linter；缺文件、hash 不同或门禁不等价时不生成 complete manifest，`close-phase --phase archived` 也会拒绝。
- **控制根交接**：`close-phase --dir <source_out_dir> --phase archived` 成功后，工具把包含 archived 事件的最新 metadata/事件链同步到 `archive_path`，刷新 manifest hash，并返回 `control_root`。`roots_verified` 起必须以该归档根作 `--dir`；源 checkout 消失不再阻断关闭留痕。
- 中断恢复：`archived` 交接未完时可在源根重放同阶段自愈；交接后从归档根 metadata.close_state 锚定下一阶段。执行细节见 steps/close.md。

### 6.1 受控 reopen

Git checkout 和逐仓提交契约由 `steps/reopen.md` 先创建/校验；然后在归档 `control_root` 调用 `reopen --metadata-json '{"active_checkout":...}' --reason ... --request-id ...`。工具校验新 checkout 分支和 HEAD，原子追加 `ticket_reopened`、将 `close_state` 从 `closed` 解冻为 null，并把旧 `delivery_verdict` 降为 `verification_pending`。禁止直接清空 close_state；那会与事件链冲突。重开后产物仍写归档控制根，代码只在 `active_checkout.path` 修改；下次关闭前用 `archive-manifest --dir <control_root> --archive-dir <control_root> --write` 就地重建 manifest。

## 7. 快照（ticket_snapshot.json）

- 每个关键步骤收尾可生成：`python3 tools/icode_control.py snapshot --dir <out_dir>` → 写入 `<out_dir>/ticket_snapshot.json`（当前阶段 / 下一合法动作 / 基线计数 / 未决项 / 最近执行轨迹与开放 attempt / 链尾 hash）。
- 校验：`snapshot --verify` 比对 snapshot 与 metadata 状态、链尾 hash 与事件链完整性（过期/篡改即 fail）。

## 8. 实机验证记录

`record-verification` 在一个事务中追加 `verification_runs` 和 `verification_recorded` 事件，不修改 `patch_history/status/completed_steps/delivery_verdict`。`--evidence` 必填；复用构建时 `--build-source reused` 还必须提供 `--artifact-identity`。embedded/camera 每个验证单元都必须附与合同完全一致的 `--profile`、`--baseline-ref sha256:<64hex>`；有量化指标时再附严格数值对象 `--metrics-json`。布尔、NaN、Infinity 或非对象在加锁写入前拒绝。

验证记录与后续 workflow 检查共享敏感材料规则：普通授权/安全说明可使用自然语言，实际凭据字段、赋值、认证头和密钥材料拒绝写入，诊断不回显凭据值。历史合法说明按同一规则只读解释，不改写受保护事件。能力预检和阶段未知恢复复用 [环境诊断](environment_diagnostics.md#请求能力与阻断恢复)，不增加独立状态机或人工审批环节。

严格原始证据通过互斥 `--evidence-bundle <path>` / `--evidence-bundle-json <{path,sha256}>` 接入同一 writer；完整合同摘要、按 cell 要求、当前文件复查与历史可读边界见[严格原始证据](serial_evidence_stages.md#3-严格原始证据)。不能导入自报“已通过”结果。

启用候选的工单还须显式传 `--candidate-id` 和 `--environment`。ID 必须有真实 current/review/run/capture 历史快照或匹配 live source，任意编造 ID 拒绝；完整快照进入 metadata/event，CLI 只显示 ID。`candidate_id` 与 embedded 的 `baseline_ref` 相互独立。查询资格使用当前 live source，捕获失败即阻断；记录旧 ID 只追加历史，不能清除当前验证债务。候选相等或严格同内容线性提交证明可复用，其余漂移需新证据。

`--supersedes-run-id` 只能引用真实已有同 cell run。`--reuse-json` 接收 `{origin_run_id,reason,scope_paths,scope_hash,comparison_ref}`，验证真实成功来源、相同设备/窗口/环境/制品/指标/测试身份，且机器比较只含文档差异与 scope 实际哈希未变。旧 run append-only；自由文字不能豁免源码/配置/依赖变化。`--direct-test-json` 的四个独立布尔 `target_built/binary_executed/test_runner_discovered/ci_registered` 与 `binary_exit_code` 精确区分直接执行、runner 发现和 CI 登记。

`build-start --dir --build-dir --candidate-id --parameters-json --request-id` 在 configure/build 前真实观察指定目录，不执行命令、不清空、不隐式排除候选内容。回执保存到 `extensions.verification.build_starts`，由带受控标记的 `metadata_updated` 事件镜像；普通 metadata-update（包括整段 extensions）不能伪造或删除它。`--build-provenance-json` 引用 start_event_id 与实际命令/工具链/architecture/源码候选/制品 SHA256/evidence_refs，机器核验空目录、产物时间和真实本地哈希。非空/增量目录在 enabled 工单可记 existing，不能称 fresh。外部目录仅用于明确构建输出，不能代替 Git execution_workspace。

`--deploy-provenance-json` / `--runtime-provenance-json` 分别保存 `{source_candidate_id,origin_build_run_id,artifacts:[{path,sha256}],evidence_refs}`，回指真实 build 事件的完整 SHA256 清单及源码，允许构建、部署副本和设备加载路径不同。部署校验本地文件；远端 runtime 只核对证据中已观测哈希，不声称工具读取了设备。合法文档复用保持 origin 的实际 source_candidate_id 和 provenance，通过已验证 origin 与 scope 证明关联新候选，不能改写旧制品的来源。

本地产物核验复用 `candidate_tracking.limits` 的文件数、累计字节和超时上限，同一 run 的 build/deploy 读取共享预算，超限不追加 metadata/event 并释放写锁；提高上限使用既有 `candidate --phase capture --limits-json`。fresh 以 ctime 核对产物是否晚于开始回执，允许可复现构建归一化 mtime，读取前后仍检查 inode/大小/mtime/ctime 一致。自由 `external_note` 的 payload 同名候选字段只作普通数据；候选输入、收据和 writer 标记仅在相应受控事件类型中解释并严格校验。

正式 `risk_profile.risk_flags/triggers`（兼容 flags）声明 real_env 风险时，新建或活动工单明确新增风险且缺合同自动标 `requirements_pending`，required 的三个数组保持空，等待设备/场景细化。它阻断 verified/debt，fast/full/override 不豁免；旧未 enabled 工单即使已有风险声明，也保持原合同语义，缺合同解释为 legacy_untracked，只读查询不迁移。显式启用候选后适用新规则。

供 status/report/debt 使用的只读 Python API：`icode_control.verification_applicability(out_dir,meta=None)` 返回 `ok/state/current_candidate_id/reasons/eligible_runs/rejected_runs`，不含完整 manifest；`ok` 表示证据有资格且满足合同，不是查询执行成功。内部 `verification_context` 与 `verification_evidence_module().eligible_latest_runs(meta,context)` 共用先筛候选/环境再取 cell 最新的判断，避免 linter 与 debt 两套规则。旧未 enabled 工单保持原 latest-run 语义。

公开 verify 阶段显式组合：`--build` 只构建，`--deploy` 只部署，`--listen`/`--test` 只验证已部署版本；`--build --deploy --listen/--test` 每阶段分别记录。公开 `--reuse` 已移除；内部 `build_source=reused` 只保留历史数据兼容。无动作选项先识别自然语言，再按实际阶段逐项调用 `action-policy`，`intent/default` 不能作为设备操作权限。

`/icode verify --build [自然语言]` 的构建记录使用 `--kind build`，固定 `layer=build`，不带 device、不允许 reused。enabled 的非空/增量构建可记 existing，fresh 必须核验开始前回执；旧未 enabled 工单保持原 fresh 合同。pass 必须提供非空 `artifact_identity` 和实际源码 `baseline`；失败或命令尚未执行则如实记 fail/inconclusive。它不能满足 deploy/physical 等其他层级验证单元。无工单只写工程 `.icode_output/build/<run_id>/build_run.json/.md`，不创建假工单或绕过已关闭工单冻结。

需要分层验收时，在 metadata 声明 `verification_contract={required,required_layers,required_consumers,required_scenarios}`，并用 `record-verification --layer --consumer --scenario --baseline` 逐单元记录。缺 `required_cells` 时保持历史语义：验证三维笛卡尔积；提供 `required_cells[]` 时仅验证显式列出的稀疏单元。只有 `required=true` 才启用 verified 门禁；每个必需单元先筛选候选/环境资格，再取最新记录，必须 `outcome=pass` 且 evidence/baseline 非空。可选 `profile=generic|embedded|camera`（缺省 generic）与 `required_metrics[]` 为指定 cell 增加量化门槛；指标合同必须带 baseline 的 `sha256:` 摘要，最新记录还须 profile 与摘要匹配、指标满足 `lt/lte/gt/gte/eq`。合同缺失、`required=false` 或未声明指标不会给纯 host/历史任务强加真实环境或性能要求。

`record-claim` 在一个事务中追加 `claims` 和 `claim_recorded` 事件。`kind` 仅允许 `fact/inference/unobserved/refuted`；所有 claim 必须写明 `source` 和“该证据不能证明什么”的 `boundary`，`fact/refuted` 还必须至少有一条 `--evidence`。普通 `metadata-update` 与通用 `event` 均不得伪造 claim。

## 9. 故障边界（控制面不可用时）

`tools/icode_control.py` 缺失、损坏或执行环境异常时，vNext 的状态、普通 metadata、事件、验证记录、关闭阶段和全局索引写入一律 **fail-closed**：停止变更，报告故障与修复入口。只读诊断可继续。禁止通过手工直写 metadata/index 绕过门禁；`control_plane_degraded=true` 仅作为历史遗留检测标记。

控制账本不可读时先运行只读 `repair --dir <out_dir>`：它区分「需要升级控制面（引用定义在 `.ico_storage` 侧库中且摘要自洽）」「账本引用的定义缺失」「定义被篡改」，并给出下一步；该命令不写任何状态，可重复执行。确认工单不可恢复后，可用 `quarantine --dir <out_dir> --apply` 把目录移入同级 `.quarantine/` 并标记索引 `stale_reason=quarantined`（默认 dry-run，已隔离时幂等返回）。单个普通工单账本不可读不会冻结工作区：阶段发现记录 diagnostic 后继续；只有该工单带 `stage_program`/`stage_binding` 或 `stage_control` 事件时才按阶段证据 fail-closed。不要手工改写账本或删除工单来“修复”。

## 10. 子命令速查

| 子命令 | 用途 | 关键参数 |
|---|---|---|
| create | 原子创建工单+出生事件 | `--dir --ticket-id --requirement --birth [--metadata-json]` |
| create-next | UI 安全创建：原子分配编号、出生并写索引 | `--workspace --requirement --request-id [--index]` |
| resolve-ticket | 身份解析（多义即拒绝；可筛状态/产物/init 完整度） | `--ticket` / `--dir` / `--latest` + `--workspace [--require-status ...] [--require-artifact ...] [--require-init-ready]` |
| validate | 工单整体校验 | `--dir`（`--skip-linters` 仅限夹具） |
| transition | 状态流转 | `--dir --to [--delivery-verdict] [--request-id]` |
| event | 追加事件 | `--dir --type [--payload] [--request-id]` |
| step | 步骤端口/边界/终结回执 | `--dir --step --phase [--attempt --boundary --outcome]` |
| artifact | 记录 outputs 合同内产物 | `--dir --step --attempt --path [--scope]` |
| inspection | 准备联审清单、登记实际 Read、只读校验 | `--dir --step --attempt --phase [--read-phase --path --related --scope --baselines-json]`；见 [inspection_worklist.md](inspection_worklist.md) |
| operation | 长动作开始/终结回执 | `--dir --phase [--name --opclass --attempt --outcome]` |
| stage | 受控顺序阶段计划、绑定、报告与只读投影 | `--dir --phase`（register / bind / review / check）；参数与可信确认边界见[阶段真源](serial_evidence_stages.md#5-阶段报告与用户确认) |
| policy | 查询 Retry/Fallback 策略 | `--opclass --failure [--attempts]` |
| trace | 统一执行轨迹（只读） | `--dir [--limit]` |
| index-write | 索引单一 writer | `--ticket-dir` |
| index-update | 更新索引独有字段 | `--ticket-id [--increment-hit] [--set-json]` |
| migration | legacy→v3 迁移 | `--dir [--apply]` |
| repair | 只读诊断账本并区分升级/缺定义/篡改 | `--dir` |
| quarantine | 隔离不可读工单目录并标记索引 stale | `--dir [--apply] [--index]` |
| record-verification | 原子记录验证 | `--dir --kind --outcome --evidence [--layer --consumer --scenario --baseline --profile --baseline-ref --metrics-json] [--evidence-bundle 或 --evidence-bundle-json]` |
| build-start | 机器观察构建前目录/候选 | `--dir --build-dir --candidate-id --parameters-json --request-id` |
| record-claim | 原子记录证据结论 | `--dir --kind --statement --source --boundary [--evidence ...]` |
| record-agent-spawn | 调用前原子记录 Agent 边界 | `--dir --task-scope --expected-artifact --evidence-boundary --join-condition --backend --model --capability --request-id [--stage-action]`；显式阶段动作不从 task-scope 文本推断 |
| record-agent-result | 原子终结 Agent 调用 | `--dir --spawn-id --result --adopted --adoption-reason --evidence-ref --summary --request-id` |
| archive-manifest | 生成/校验归档 hash 清单 | `--dir --archive-dir [--write]` |
| close-phase | 关闭阶段记录 | `--dir --phase [--request-id]` |
| reopen | 在归档控制根解冻 closed 工单 | `--dir --metadata-json --reason [--request-id]` |
| snapshot | 快照生成/校验 | `--dir [--verify]` |

退出码：0 成功；1 违例/fail-closed；2 参数错误；3 legacy 拒绝（提示迁移）；4 身份多义。

## 11. 只读交付事实与提交库存

`python3 tools/icode_delivery.py --dir <out_dir>` 汇总当前候选、内部评审、verification_contract/债务、run 的实际 build/deploy/runtime provenance、测试发现与提交库存。一次查询共享一个受控 `verification_context` 的 current/events，传给候选 review、验证资格和 `verification_debt.analyze_ticket(...,context=...)`；不跨查询缓存，不执行 writer、恢复事务或建锁。JSON 不倾倒源码 manifest；候选比较仍要求完整身份。报告查询 exit 0 表示读取成功，报告 `ok` 才表示当前主门禁满足；旧未绑定工单保持 `legacy_untracked`。

`scripts/submission_guard.py submit-check --metadata <file>` 在原地无提交契约时仍枚举本地源码库存。intended 仅由声明 code_files/related/命名文件种子确定，宽审查目录不是整目录提交授权；显式 `excluded_side_effects` 为 side_effects。`.so`、build、IDE/agent 与日志等启发式只能给 suggested_exclusions，未确认仍 unknown 并阻断，不能用自由文字 handoff 白名单绕过。排除边界经专用 candidate capture 登记后进入候选 ID，声明源码不能排除。工具正确处理 -z rename/delete/staged/unstaged/mode/binary 和子仓，不删除或 restore 生成物。enabled 工单还必须满足当前 code/deepcheck/audit review 与 verification_applicability，fast 不省 deepcheck；保持旧 remote/G3 检查和退出码。

`delivery_validation_report.md` 是对人展示的“工单概览”，复用这一派生路径，不另建同义 README。单独 `--markdown <out_dir>/delivery_validation_report.md` 只写 Markdown；按需独立 `--output <out_dir>/delivery_validation_report.json` 或同时指定两者，旧调用与 delivery_report[_名称] 继续兼容。正式交付角色、真实 artifact 回执、源码及其 hardlink/symlink 别名均受保护；pending 事务或坏事件链只准 stdout，不允许持久化稳定概览。生成投影不建立 artifact 回执、不开 round、不构成验证。

概览记录目标、流程 status 与当前验收的独立事实、请求/有效模式及理由、改动、最新 patch、验证边界和债务、可选 crosscheck 时效、下一步和最终计划/patch/阶段证据链接。`generated_at`、权威 metadata 的规范摘要 `metadata_revision`、当前 candidate identity 共同绑定投影；缺历史依据显示 untracked。`status=completed` 本身不能证明当前验收仍有效；追加 patch 或候选变化使历史投影 stale。状态查询与 UI 打开概览时按需检查，不能靠不断重写旧 completed 消除过期。

机器上下文入口 `tools/ticket_context.py` 提供 `build_ticket_context(out_dir, *, purpose='general')->dict` 和 CLI `--dir`；只保留身份、状态、计数、有限改动路径与材料导航，不输出 manifest/index_manifest 或全部 run 正文。`overview_freshness(out_dir,snapshot)` 可比较保存的绑定与当前权威。独立复评 fresh 必须显式用 `purpose='crosscheck_fresh'` / `--purpose crosscheck_fresh`：在读取前分支排除旧 crosscheck 和工单概览内容，连会 hash 旧 finding 的提交库存扫描也不执行；库存为 `inventory_withheld_for_fresh`，不声称主门禁通过。原工单需求/计划/audit 仍按原合同可读。普通视图可显示旧 crosscheck 时效，fresh 不提供旧裁决或 finding，不把“读后过滤”冒充独立。

UI 优先工单概览，其后是最终计划、patch 和阶段证据；按已解析 ticket 身份及白名单材料名称读取，复用现有文档安全 reader、会话鉴权和大小限制，拒绝任意路径、JSON 控制面、链接/重解析点和 hardlink。Markdown 以文本显示，不执行 HTML；不新增后台服务。完整报告的直接执行结果仍由 binary_exit_code 独立派生，runner/CI 不能代替 binary result；文档复用保留 origin 的实际源码/制品来源。crosscheck 为可选事实，not_run 中性、stale 不自动重跑，不加入主门禁。人工经验记录使用 [escape_taxonomy.md](escape_taxonomy.md)，不会自动创建 rule/skill 或同步。

## lite 原生 profile

mode=lite/workflow_version=1 通过 workflow_contract(meta) 选择三步合同。出生 --birth lite 固定模式、版本及原始需求；metadata-update 不能改写。G1/G2/G3、回退和同版重验见 [Lite](../steps/lite.md)。lite-review 登记当前 attempt 并返回只读输入引用。宿主原生子代理返回后，record-agent-result 签收绑定 challenge 的回执和报告。同一 request_id 须匹配原报告摘要。可信适配器的身份或不可用事实在进入 Code 时冻结；降级审核只能支持 verification_pending。阻断项按 [Lite 审核合同](lite_review.md) 登记和复审。历史 CLI 事件可读取。record-verification 的新必需失败在同一事务中撤销已验证投影并记录 lite_invalidation；新增 pass 仍需受控重验。
