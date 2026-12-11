# /icode status - 工单状态查询 + verdict 标注

**命令**:
- `/icode status`：只读查当前工单状态
- `/icode status --verdict <ticket_id> <verified|disproved|superseded> "<reason>" [--correct "<正确方向>"] [--source <machine_test|review|user|auto_signal>] [--replacement <ticket_id>] [--dependency <module>:<commit>[:<path>]]...`：手动标注工单方向结论（双写 metadata + 全局索引）
- `/icode status --scan`：批量扫描 unknown 完成态工单的证伪信号，提示标注
- `/icode status --validate [N]`：机器校验工单产物集完整性（产物缺件 / status 词表外 / code_files 空），只读 + 输出问题清单
- `/icode status --pending [--project <path>]`：跨工单汇总 required 验证单元的未完成/失败/证据缺失债务，只读源工单
- `/icode status --doctor`：只读环境诊断，不要求存在工单；区分核心安装、注册配置和会话工具状态

**产出**: 默认无（只读）；`--verdict` 写 `{ICODE_OUT_DIR}/.ico_metadata.json` + `~/.claude/icode_data/index.json`（不写工程内源码文件）；`--scan` / `--validate` 只读 + 输出提示/问题清单；`--pending` 只读源工单并写 `<project>/.icode_output/verification_debt.json/.md` 派生报告
**会话**: 主会话

## 定位

会话中断后恢复时，用户不知道当前在哪个步骤。此命令默认纯读 metadata 输出摘要帮助快速定位；`--verdict` 给历史工单标方向结论（防误导新需求，详见 SKILL.md「verdict 字段族」+「注入形式·按 verdict 分流」）；`--scan` 批量识别可能被证伪但未标注的旧工单（治本，比一个个手动标高效）。

## 环境诊断（`/icode status --doctor`）

先读取 [环境诊断与现场登记](../references/environment_diagnostics.md)。运行 `python3 tools/mcp_doctor.py --json`；用户明确提供源码根时附 `--source <源码根>`，明确工单时附 `--ticket-dir <工单目录>`。没有工单也可执行，不套用下方 latest 检测。只报告问题与修复入口，不写注册、不启动进程、不要求重建工单。用户明确授权修复时，可执行 `python3 tools/mcp_doctor.py --fix`（只处理有导出条目的受管 server，写前备份，可加 `--probe` 验证握手）；不得把静态诊断或自动修复当作会话已加载。默认检查已存在的 Codex TOML；解析器缺失或宿主未检查必须明示，不能写成正常；同步后会话仍需真实工具调用验证。

## 模式一：默认只读查询（`/icode status`）

严格证据或阶段计划命中时按 [串口、证据与阶段验收真源](../references/serial_evidence_stages.md)展示当前文件重核结果、阶段报告/challenge 和阻断原因；阶段信息读取 `icode_control.stage_projection`，不从普通 metadata 猜接受状态。坏引用保留 blocked，查询不确认、不重放动作、不写第二套阶段状态。

1. 执行目录管理中的「检测最新目录」逻辑，确定 `ICODE_OUT_DIR`
2. 默认先运行 `python3 tools/ticket_context.py --dir {ICODE_OUT_DIR}` 读取紧凑权威投影；不把整份 metadata、源码 manifest 或全部验证历史注入上下文。确需拓扑、方向标注等额外字段时，再定点读取 `.ico_metadata.json` 对应字段。
3. 运行 `python3 tools/icode_control.py trace --dir {ICODE_OUT_DIR} --limit 10`；成功时把开放 step/operation 与最近轨迹并入摘要，失败时明确标「执行轨迹不可验证」，不得用猜测补齐。
   紧凑视图包含当前候选 ID、内部评审新鲜度、验证状态/债务计数、改动范围、请求/有效模式及理由、最新 patch、下一步与材料导航。需要具体 run 的实际 build/deploy/runtime 来源、直接测试四项独立事实或完整提交库存时，再运行 `python3 tools/icode_delivery.py --dir {ICODE_OUT_DIR}`。查询执行成功与报告 `ok` 分开：stdout 查询退出 0 不代表已满足交付；`legacy_untracked` 不补造评审。未完成事务或事件链不一致显示 blocked，禁止查询时恢复事务、建锁或改工单。
   人的默认阅读入口是 `{ICODE_OUT_DIR}/delivery_validation_report.md`（工单概览）；展示 `overview.state` 与生成时间，`stale` 时明确概览已过期、`untracked` 时不能声称已核验。缺失时提供按需生成命令 `python3 tools/icode_delivery.py --dir {ICODE_OUT_DIR} --markdown {ICODE_OUT_DIR}/delivery_validation_report.md`；查询本身不生成文件。需要设计→最终计划、追加修改→patch、追溯→阶段证据，按 `materials` 导航，不要求一口气读全部材料。
   详细事实中的 `environment_observations` 表示思考/MCP 降级统计；`untracked`/`partial` 如实保留，出现问题给出 `status --doctor` 入口。统计口径与会话验证边界见上述共享参考。
   可选 crosscheck 仅显示事实：没有记录为中性 `not_run`，不推荐、不阻塞；有效历史可显示 `current(pass|changes_recommended)`，源码漂移显示 `stale`，无候选的旧记录附 `legacy_untracked`。不自动启动或重跑 crosscheck，也不把其结果加入主门禁。
4. 输出状态摘要：

```
最新工单: .icode_output_N (ticket_id)
需求: {requirement}
状态: {status}（{status中文说明}）
模式: {紧凑视图 mode.requested / mode.effective / mode.reasons 分别展示请求模式、有效模式和理由，缺历史依据为 untracked；不能以请求 fast 推断实际仍 fast}
方向结论: {verdict 字段读取方式：直接读 metadata.verdict 字段，缺失视为 "unknown"；显示 verdict + verdict_reason 摘要（若有）}
验证结论: {delivery_verdict 字段读取方式：直接读 metadata.delivery_verdict 字段，缺失视为 "未回填"；显示枚举值，verified=已验证 / verification_pending=流程完成但验证待完成 / blocked=验证被外部阻塞 / not_applicable=不需要该类验证。注意与"方向结论"正交：方向结论答"方案方向对不对"，验证结论答"验证动作完成没"；worktree 工单标注 verified 时提示核对 target 身份（O-6/O-7）}
范围契约: {scope_contract 字段读取方式：直接读 metadata.scope_contract，缺失视为 "未冻结"；显示 summary 摘要（截断 ≤60 字）+ 冻结时间。requirement_deltas 读取：缺失视为 []；存在未分流条目（classification 未定 / needs_user_confirm 未确认 / needs_replan 未重审）时显示「⚠️ 有 N 条未分流语义变更」——提示先分流再继续} 
schema: {template_version 字段读取方式：直接读 metadata.template_version 字段，缺失视为 "未知"；显示 schema 版本 + migration_log 长度，如 "v1.1 (3 migrations, 最近 2026-07-25 12:34)" 或 "v0（待迁移）" 或 "未知（field 缺失）"}
worktree: {worktree_path 字段读取方式：读 metadata.active_checkout（缺失按 [references/worktree_isolation.md](../references/worktree_isolation.md) §3.7 用 worktree_path 内存推导，不写回），null 显示「主仓」；非 null 显示路径 + branch（如 "…/<repo>-wt-<ticket-slug>（分支 icode/<ticket-slug>）"，另注意续跑须 cd 进该 worktree，见 [references/worktree_isolation.md](../references/worktree_isolation.md) §2）；wt_degraded=true 时附注「（降级原地，未用 worktree）」}
拓扑: {active_checkout 字段读取方式：读 metadata.active_checkout，缺失则按 [references/worktree_isolation.md](../references/worktree_isolation.md) §3.7 用 worktree_path 内存推导（不写回）。vNext 仅 `close_state=closed` 显示「已关闭，基线 {submitted_baseline 前 12 位}」；只有 legacy 工单才以“有 submitted 基线且 active_checkout=null”兜底判关闭。active_checkout 非 null 则显示「{path}（分支 {branch}，{state}）」，即使保留历史 submitted_baseline 也不误判为仍关闭。state 为 `preparing` 时附注「迁移中，未获活动权」。迁移状态：migration 非 null 时附注「迁移: {migration.state}」。历史 checkout：{checkout_history 长度与 state 分布}。**双活动根检测**：按统一拓扑门禁核对规范化真实路径；同一真实根只计一次，不同活动根或路径无法核验时 BLOCKED，输出冲突路径 + dirty/commit，禁止自行选择"较新的那个"（§3.8）。reopen 工单另显示 `artifact_root`，明确代码根与产物根分离}
已完成: {completed_steps 链路，如 log -> 1 -> 2 -> 3 -> 4}
下一步: {根据续跑判定规则推断，如 "/icode deepcheck (步骤5复检)"}
代码文件: {code_files 列表，无则"未编码"}
执行轨迹: {open_steps/open_operations；最近 step/gate/operation/state 事件与 duration/result/route 摘要；均空显示"尚未接入执行回执（legacy-untracked）"}
索引工单: {全局索引 tickets 数} 条（stale: {stale=true 条数} 条 / disproved: {verdict=disproved 条数} 条）（用 `json.load` 全量解析 `~/.claude/icode_data/index.json` 的 `tickets` 数组取长度并统计 stale=true / verdict=disproved 数，禁止按行截断--「前 50 行」仅适用于 project_docs 章节）
```

**`status` -> 中文说明映射**（与 SKILL.md `status` 词表一致；机器真源是 `gates.json` 的 `state_machine.states`，按工单 profile 解析）：

| status | 中文说明 |
|--------|----------|
| `log_in_progress` / `log_done` | 日志根因分析中 / 完成 |
| `init_in_progress` | 步骤0 需求初稿讨论中 |
| `plan_done` | 步骤1 计划完成 |
| `review_in_progress` / `review_done` | 步骤2 审查中 / 完成 |
| `plan_finalized` | 步骤3 定稿完成 |
| `code_in_progress` / `code_done` | 步骤4 编码中 / 完成 |
| `deepcheck_in_progress` / `deepcheck_done` | 步骤5 复检中 / 完成 |
| `completed` | 步骤6 终审完成（full/lite 共同终态） |
| `debug_in_progress` / `debug_done` | debug 隔离流分析中 / 完成（`debug_done` 是 debug 流终态） |
| `lite_prepare_in_progress` / `lite_prepare_done` | lite 准备阶段（合同/范围形成）进行中 / 完成 |
| `lite_code_in_progress` / `lite_code_done` | lite 实施阶段进行中 / 完成 |
| `lite_review_in_progress` | lite 独立审核阶段进行中（回执绑定 `lite_review_report`，成品报告为 `lite.md`） |

5. 若无 `.icode_output_N` 目录，输出提示："未找到工单目录，请先运行 /icode start/init/log"
6. **debug 工单隔离**（详 [references/debug_mode.md](../references/debug_mode.md)）：本模式默认**只看正常工单**——`ls .icode_output/.icode_output_*` 仅匹配正常目录，天然排除 `.icode_output/.debug/.icode_output_*`。**debug 工单不入本模式的查询范围**。如需查 debug 工单，手动 `ls .icode_output/.debug/` 或直接 `cd .icode_output/.debug/.icode_output_N/` + Read `.ico_metadata.json`

## 模式二：verdict 手动标注（`/icode status --verdict ...`）

**用途**：给历史工单标方向结论，让历史检索注入按 verdict 分流（disproved 反转避坑、superseded 注替代指针），防止已被证伪/取代的工单误导新需求。**典型场景**：某工单核心方案实机证伪已回退，标 `disproved` + 正确方向，后续新需求命中时反转注入避坑而非正面借鉴。

**参数**：
- `<ticket_id>`：必填，目标工单 id（如 `myproject-5-a3f2`）。可用 `/icode status` 查当前工单，或在 `~/.claude/icode_data/index.json` 按 ticket_id 查任意历史工单
- `<verified|disproved|superseded>`：必填，verdict 值
- `"<reason>"`：必填，`verdict_reason`（≤150 token）。`disproved` 时填证伪原因（如"某接口实机发现语义是重置而非冻结，方案从根上不可行"）
- `--correct "<正确方向>"`：可选，`correct_direction`（≤150 token）。`disproved`/`superseded` 时建议填（反转注入避坑的核心载体），如"改用上报抑制机制替代暂停数据流"
- `--source <machine_test|review|user|auto_signal>`：可选，`verdict_source`，默认 `user`
- `--replacement <ticket_id>`：可选，`superseded` 时填替代工单 id
- `--dependency <module>:<commit>[:<path>]`：可选，可多次。`disproved`/`superseded` 时填证伪前提依赖的外部模块（支持硬复活）。`module`=模块名、`commit`=证伪当时的 commit SHA（`git rev-parse HEAD` 只读）、`path`=该模块代码路径（`git -C` 定位用，可省略）。填后 `--scan` 能检测该模块 commit 变化，变了置 `verdict_review_needed=true` 降级注入（防漏过后来又可行的方向）

**执行流程**：
1. **定位工单**：按 `<ticket_id>` 在 `~/.claude/icode_data/index.json` 查找条目（`json.load` 全量解析，找不到则报错退出）；由条目的 `project_path` + `out_dir` 定位工单目录的 `.ico_metadata.json`
2. **校验产物存在**：`test -d {project_path}/{out_dir}` 失败则报错（工单产物已删，无法标注）
3. **双写 verdict 字段**（metadata + index 同步，原子写回）：
   - 读 metadata `.ico_metadata.json` + index 对应条目
   - 写 `verdict` / `verdict_reason` / `correct_direction` / `verdict_source` / `verdict_at`（运行时取系统时间 `date +%Y-%m-%dT%H:%M:%S`，禁写死，同 `last_used_at` 约定）
   - `superseded` 时额外写 `superseded_by`（来自 `--replacement` 参数）
   - 若有 `--dependency` 参数：写 `verdict_premise_deps`（数组，每条 `{module, commit, path}`）+ 初始化 `verdict_review_needed=false`（首次标注未检测前为 false，后续由 `--scan` 或检索命中被动检测改写）
   - **幂等覆盖**：已有 verdict 也覆盖（刷新 `verdict_at`），不报错；verdict 变化时记录新 verdict_at
   - vNext 先调 `python3 tools/icode_control.py metadata-update --dir <out_dir> --set-json '<verdict 字段对象>' --request-id '<唯一键>'` 原子写回并留事件，再调 `python3 tools/icode_control.py index-write --ticket-dir <out_dir>` 同步镜像字段；禁止手工读-改-写 metadata/index
4. **输出确认**：`✅ 已标注 {ticket_id} verdict={verdict}（source={source}）；后续检索命中将按 verdict 分流注入（disproved 反转避坑 / superseded 注替代指针 / verified 正常借鉴）`

**反偷懒**：
- **禁止无 reason 标 disproved**：`reason` 是反转注入避坑的依据，必填
- **禁止标 disproved/superseded 不标 correct_direction**：`correct_direction` 缺失则降级注入 ADR+⛔警告，价值打折，应尽量补全（`--correct`）
- **禁止编造 verdict**：verdict 须基于实证（实机验证/审查结论/用户确认），不得猜测；`verdict_source` 须如实标

## 模式三：批量识别证伪信号（`/icode status --scan`）

**用途**：扫描所有 `verdict=unknown` 的完成态工单（`status=completed`）的 `00_init.md` 末轮对话摘要 + `06_audit.md`，识别含证伪信号的，提示用户标注。**同时扫 `disproved`/`superseded` 工单的 `verdict_premise_deps`**，检测证伪前提依赖的模块 commit 是否变化，变了置 `verdict_review_needed=true`（硬复活检测，防漏过后来又可行的方向）。解决"旧工单没标 verdict 但可能有坑"+"已标 disproved 但依赖更新可能又可行"的批量治理。**只读 + 提示，不自动写 verdict**（NLP 判方向不可靠，必须用户确认后用 `--verdict` 标注；但 `verdict_review_needed` 是客观 commit 比对，可自动写）。

**执行流程**：
1. Read `~/.claude/icode_data/index.json`，`json.load` 全量解析 `tickets` 数组
2. **筛选两类对象**（均要求 `status="completed"` 且 `stale=false`；未完成态/stale 跳过）：
   - **A·unknown 候选**：`verdict` 缺失或为 `"unknown"`（找证伪信号，提示标 disproved）
   - **B·disproved/superseded 候选**：`verdict` 为 `"disproved"`/`"superseded"` 且 `verdict_premise_deps` 非空（检测证伪前提依赖变化，硬复活）
3. **对 A·unknown 候选**：
   - Read 其 `{project_path}/{out_dir}/00_init.md` 的「对话摘要」章节末轮（若存在）
   - Read 其 `{project_path}/{out_dir}/06_audit.md` 的「结论」段（若存在）
   - **信号词匹配**（粗筛，零 LLM）：扫末轮/结论是否含证伪信号词：`回退|从根上不可行|方案被推翻|已回退|不可行|证伪|放弃|废弃|改为|改用|替代方案|实机发现|与预期不符|方案失败|重置`
4. **对 B·disproved/superseded 候选（复活检测）**：
   - 读其 `verdict_premise_deps`（空数组跳过--无硬复活能力，靠软复活）
   - 对每个 dep，取当前 commit：`git -C {dep.path} rev-parse HEAD`（只读，stale 白名单内；`dep.path` 目录不存在则记 `path_gone`，视为变化）
   - 若 `dep.commit != 当前 HEAD`：证伪前提依赖已变化，调 `index-update --ticket-id <id> --set-json '{"verdict_review_needed":true}'`；不写 verdict 本身
   - 若所有 `dep.commit == 当前 HEAD`：经同一 `index-update` 入口置 `verdict_review_needed=false`
5. **汇总输出**（按信号/变化命中数排序）：

```
=== 扫描结果 ===

⚠️ A·疑似证伪（unknown 完成态，建议标 disproved）：
  1. {ticket_id}（{requirement_summary 摘要}）
     信号：末轮「{匹配的信号词 + 上下文片段}」
     建议命令：/icode status --verdict {ticket_id} disproved "{证伪原因}" --correct "{正确方向}" --dependency {module}:{commit}:{path}
  2. ...

🔁 B·证伪前提待重新评估（disproved/superseded，依赖已变化，已置 verdict_review_needed=true）：
  1. {ticket_id}（disproved）
     证伪依赖：{module}@{旧commit}（当前 {新commit}，已变化）
     后续命中将降级走 unknown 对抗质疑（不硬避坑）
     建议：重新评估证伪前提是否仍成立
       - 仍成立：/icode status --verdict {ticket_id} disproved "..." --dependency {module}:{新commit}:{path}  # 刷新依赖 commit
       - 已失效：/icode status --verdict {ticket_id} unknown  # 复活为 unknown（方向可重新考虑）
  2. ...

✅ A·无证伪信号（unknown 保持/标 verified）：{K 个}
✅ B·证伪前提未变（disproved/superseded 保持硬反转）：{L 个}

ℹ️ 跳过：未完成态 X / stale Y / 无 premise_deps（靠软复活）Z
```

6. **不自动写 verdict**：只输出建议命令，用户确认后手动执行 `--verdict` 标注；但 `verdict_review_needed` 是客观 commit 比对，步骤4 已自动写
7. 若无对象（无 unknown 完成态 + 无 disproved/superseded with premise_deps），输出"无可扫描对象"

**反偷懒**：
- **禁止自动判定 verdict**：信号词只是提示，必须用户确认后用 `--verdict` 标注（防误判--"回退"等词在正常上下文也出现）
- **禁止跳过 06_audit.md**：有些证伪写在终审结论而非 00_init 末轮，两处都要扫
- **禁止只扫当前工程**：`--scan` 扫全局索引所有 unknown 完成态工单（跨工程批量治理）

## 模式四：产物集完整性校验（`/icode status --validate [N]`）

**用途**：机器校验工单产物的"机制合规"（防"内容正确、机制不合规"——产物缺件 / 文件名自造 / `status` 词表外 / metadata 关键字段缺失）。`--validate` 默认校验最新工单，可选参数 `N` 指定 `.icode_output_N`。产出：只读 + 问题清单，不自动改文件。

**执行流程**：

0. **落点约束（worktree 工单）**：读 metadata `active_checkout`（缺失按 [references/worktree_isolation.md §3.7](../references/worktree_isolation.md) 用 `worktree_path` 推导），非 null 时先核对当前 cwd 就是 `{active_checkout.path}`。普通 worktree 工单在该 checkout 校验产物；**reopen 工单**则从 `.icode_output/.active_ticket.json` 取 `control_root`，在归档根校验产物/事件，同时在 active checkout 校验代码。null（原地工单）直接执行。
1. 确定工单目录：`--validate` → 用「检测最新目录」逻辑；`--validate N` → 指定 `.icode_output/.icode_output_N`
2. 运行机器校验（Bash 一行命令，输出逐项结果，任何一项不通过记入问题清单）：

```bash
python3 -c "
import sys
sys.path.insert(0,'{ICODE_SKILL_ROOT}/tools')
import icode_control as ctl
d='.icode_output/.icode_output_'+('N' if len(sys.argv)<2 else sys.argv[1])
r=ctl.artifact_set_report(d)
profile=r['profile']; st=r['status']; missing=r['missing']
have=len(r['present']); need=len(r['required']); rounds=r['review_round_json']
miss_txt='无' if not missing else ','.join(missing)
status_txt='词表内' if r['status_legal'] else '词表外(禁止自定义,见 SKILL.md status 枚举)'
if r['code_files_empty']:
    cf_txt='空/缺失(实施阶段必须记录)'
elif r['code_files_required']:
    cf_txt=str(r['code_files_count'])+' 个'
else:
    cf_txt='尚未进入实施,暂不要求'
print(f'工单 {d}')
print(f'  profile: {profile}')
print(f'  产物: 存在 {have} 份; 必需 {need} 份, 缺失 {miss_txt}; review_round_*.json {rounds} 个')
print(f'  status: {st} {status_txt}')
print(f'  code_files: {cf_txt}')
sys.exit(0 if r['ok'] else 1)
"
```

判据由 `ctl.artifact_set_report` 提供（**单一真源**）：状态词表与该 profile 的 `state_machine.states` 一致，必需产物按 profile 取值——full 为 6 份主流程产物，lite 无步骤 Markdown、只在 `completed` 后要求 `lite.md`。**禁止在文档或脚本的可执行片段内另抄一份状态词表**（人类速查镜像见 SKILL.md；曾因硬编码旧词表把 `lite_prepare_in_progress` 误判为词表外）。

3. **拓扑检查（接入共享检查器）**：按 [references/worktree_isolation.md](../references/worktree_isolation.md) §3.8 执行统一拓扑门禁（只读），输出 verdict：
   - `pass` → `✅ 拓扑判定：PASS（单活动实现根）`
   - `repairable` → 列出可逆 metadata 修复项（如 active_checkout 缺字段可由 worktree_path 推导），**只报告不自动改**（`--validate` 只读契约）
   - `blocked` → `⛔ 拓扑判定：BLOCKED` + 输出冲突路径与各自 dirty/commit 情况（双 active / 迁移中断 / 子仓逃逸 / cwd 不符），提示先 `/icode worktree --update` 或人工裁决
4. **结果汇总**：全部通过 → `✅ 工单 {N} 产物集完整性通过`；有缺项 → 列出问题清单，按级别提示（产物缺失 / status 词表外 = L1~L2，先回对应步骤补齐；`code_files` 空 = L2）。**只读提示，不自动改**——修复动作仍由对应步骤执行

**与步骤6 终检的关系**：步骤6 完成前自检也内置同一判据（见 [06_audit.md](06_audit.md)「产物集完整性终检」）；`--validate` 是独立任意时刻可跑的校验器（含已 `completed` 的历史工单回查），判据一致不另立第二套。

**反偷懒**：
- **禁止改动文件**：`--validate` 纯只读，发现问题提示走对应步骤修复，不在此模式内 Write/Edit
- **禁止用"内容好"豁免缺件**：产物缺失就是不合规，即使会话里讨论过，磁盘上缺 = 下游步骤/回读断链

## 模式五：验证债务查询（`/icode status --pending`）

**用途**：把 `verification_contract.required=true` 的 `layers × consumers × scenarios` 展开，按单元读取最新 matching `verification_runs`，生成跨工单待验证队列。它只回答“还欠什么验证”，不修改 verdict、metadata、事件链或全局索引。

执行：

```bash
PROJECT_ROOT="<--project 或当前工程根>"
python3 tools/verification_debt.py pending \
  --project "$PROJECT_ROOT" \
  --output "$PROJECT_ROOT/.icode_output/verification_debt.json"
```

判定合同：required 单元只有最新 run 为 `pass` 且 `evidence`、`baseline` 均非空才算满足；缺失、`fail`、`inconclusive`、证据空或 baseline 空都形成债务。合同缺失的旧工单只标 `legacy_untracked`，不得反推/虚构 required 维度；全局 index 的陈旧路径写入报告 `errors/status=partial`，不阻断项目内可读取工单的汇总。

输出先给总债务数，再按 ticket/layer/scenario 列阻断原因和建议动作。报告是可删除重建的派生产物，禁止把生成报告等同于执行验证。

## 思考分级（L0：不强制思考）

机器摘要默认由 `python3 tools/ticket_context.py --dir <out_dir>` 只输出紧凑 stdout。人的工单概览按需使用 `python3 tools/icode_delivery.py --dir <out_dir> --markdown <out_dir>/delivery_validation_report.md`，仅写这份 Markdown；需要 JSON 时才附 `--output <out_dir>/delivery_validation_report.json`，旧 JSON 单输出与 JSON+Markdown 调用、`delivery_report[_名称]` 均兼容。只覆盖同一可重建派生路径，不覆盖正式 delivery_files、受控 artifact 回执、源码、metadata/events/index 或 crosscheck 产物。pending 事务禁止持久化，stdout 仍可只读报告阻断；不伪造 artifact 回执，不执行构建/验证，不改变状态，不自动提交或清理生成物。

默认只读模式、`--scan`、`--validate` 与 `--pending` 为 **L0（确定性执行，不强制思考）**。`--verdict` 标注模式是结构化字段写入（非思考/审查/编码），同样为 **L0**，但须遵守本文件「反偷懒」约束。
## MCP 推荐

默认只读模式不调用 sequential-thinking；`--scan` 批量扫描是**零 LLM** 信号词匹配（见上方「模式三」步骤 3，不调 cheap-research `extract`）；`--validate` 纯机器校验；其余 MCP 按路由真源判定，不默认调用。

**强制约束**：🟢/🟢*/⚪ 语义 + 双保险机制（执行步骤内嵌 + thinking_core gate）详见 [SKILL.md「MCP 调用覆盖强制化」](../SKILL.md) + [references/mcp_per_step.md「双保险机制」](../references/mcp_per_step.md)；本步骤表内的 🟢/🟢* 标注按上方真源判定。

**派生报告按需生成**：`verification_debt.py` 默认只写 `--output` 指定的 JSON；需阅读或导出 Markdown 时再提供 `--markdown <路径>`。旧双文件调用仍兼容，不删除历史报告。

## lite 状态

mode=lite 时按 workflow_contract(meta) 展示三阶段与真实 completed_steps，completed 不映射旧 audit/六步。状态、candidate inspect、validate/snapshot 和派生 lite.md 共用真实控制面事实；不能把“代码已审核，外部验证待完成”显示成 verified。
