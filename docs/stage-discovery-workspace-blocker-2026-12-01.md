# 缺陷报告：新旧版本控制面混用导致工作区建单被冻结

> **报告对象**：ICODE skill
> **报告日期**：2026-12-01（v3，见 §0 修订说明）
> **现场**：`<workspace>`
> **版本现场**：**安装版 v2.44.0**（`~/.agents/skills/icode`） · **仓库版 v2.46.2**（`<skill-repo>`）
> **严重级别**：**High** — 阻断整个工作区建单；错误信息误导；无官方恢复手段
> **一句话**：仓库版 ≥2.46.2 把大 manifest 改成「内容寻址 side store + 事件留引用」；**安装版 2.44.0 的读取器不认识这个特性**，于是读不了新版写过的工单，进而被 `stage` 探测放大成"整个工作区不可信"，**冻结全部建单**。

> ⚠️ 行号以 **仓库版 v2.46.2** 为准；涉及安装版差异处会标注。

---

## 0. 修订说明（v1 → v2 → v3）

本轮结论经过两次自我推翻，均以实验为准，保留全过程以免后续误判：

| 版本 | 当时的结论 | 状态 |
|---|---|---|
| v1 | "某事件引用了从未注册的 manifest 定义 → 账本已损坏" | ❌ **错**。账本完好，定义就在盘上 |
| v2 | "写入方用外部脚本把定义外置到 `.ico_storage`，工具从不读它 → 必然失败" | ⚠️ **半对**。机制描述对，但**归因错**：不是"外部脚本发明"，而是**本仓 36bb1cc 起的正式特性**，只是安装版太旧 |
| v3 | **版本错配**：仓库版写出了 side store 账本，安装版无 `definition_store` 支持；真正该修的是「旧/任意读取器不得因单个工单不可读而冻结工作区」 | ✅ 已用仓库版实测读取成功验证 |

推翻了哪些早期说法（避免后人沿用）：

- ❌ "`discovery.line = 121` 是故障行" → **是误解**。它只是"逐行读取时最后处理到的行号"，解码发生在读完所有行之后。真正触发点是 **event #1**。
- ❌ "文件名 ≠ 文件内容 SHA256 说明文件坏了" → **设计如此**：文件名是 `_manifest_digest_bytes(kind, canonical(rows))`，不是文件字节哈希。
- ❌ "账本需要手工修/迁移" → **不需要**。用支持 side store 的读取器即可原样读取，零改动。

---

## 1. 现象

```bash
py -3 <skill>/tools/icode_control.py create \
  --dir <ws>/.icode_output/.icode_output_33 \
  --ticket-id <workspace>-33 --requirement "..." --birth init
```

```json
{
  "ok": false,
  "error": "stage: stage discovery control ledger hash/schema/identity is damaged; candidate storage: candidate storage ledger: missing or forward manifest reference: 54abb2c5598aa9a3c6649cdf9f5d9197292a94a451eb96588da5754454128f3b",
  "gate_id": "stage_gate",
  "discovery": {
    "path": "...\\.icode_output\\.icode_output_32\\.ico_events.jsonl",
    "control_root": "...\\.icode_output\\.icode_output_32",
    "ticket_id": "<workspace>-32",
    "line": 121,
    "reason": "invalid_candidate_storage"
  },
  "recovery": {
    "action": "repair_control_ledger",
    "message": "Restore the authenticated stage locator or repair this control state from trusted records, then retry; do not discard unverifiable history."
  }
}
```

`create-next --workspace <ws> ...`（UI 路径）返回**同一错误**。

---

## 2. 影响面

| 项 | 实际 |
|---|---|
| 能否新建工单 | **否**（`create` / `create-next` 全失败） |
| 故障工单内容是否有效 | **是**：121 事件、哈希零不匹配、链无断点；用仓库版可完整读取 |
| 故障工单是否与 stage 有关 | **否**：metadata 无 `stage_program` / `stage_binding`；事件中 `stage_control` 命中 0 次 |
| 触发条件 | 工作区中任一工单由**较新版本**写入（带 side store），而当前读取器**较旧** |
| 是否偶发 | **否**，稳定复现；且只要该目录还在，所有建单永久失败 |

**为什么会普遍发生**：安装版（用户机器上的 skill）通常滞后于仓库版；只要有任一会话用新版写过工作区，之后再落入旧版就整区冻结。**这不是罕见边界，而是常态版本漂移的必然结果。**

---

## 3. 最小复现

最快方式（无需真实工单）——用本仓新增的自检：

```bash
py -3 tools/diagnose_definition_skew.py --selftest
```

它在一个临时目录里合成"定义仅存在于 side store"的最小账本并断言：
旧读取器报 `missing or forward manifest reference`；带 `definition_store` 的读取器可还原；篡改定义必须被拒。

复现真实现象：

1. 用**仓库版（≥2.46.2）**在一个工作区建工单（会产生 `.ico_storage/definitions/`）。
2. 把安装版切回 **v2.44.0**（无 `definition_store`）。
3. 在同一工作区执行任何 `create` / `create-next` → 报 §1 错误，**整个工作区无法建单**。

---

## 4. 根因

### R1（触发源）版本错配：写侧有新特性，读侧没有

**写侧（仓库版 ≥2.46.2，commit `36bb1cc` "compact birth manifests"）**
`tools/candidate_storage.py:321-329`：首次定义时写入内容寻址 side store，事件里只留引用。

```python
if self.encode and self.define and self.definition_store is not None:
    self.definition_store.save(kind, key[1], rows_json)      # -> .ico_storage/definitions/<kind>/<sha>.json
    ...
    return {_MARKER: {"storage_version": 2, "kind": kind, "sha256": key[1]}}
```

**读侧（仓库版）**：`tools/icode_control.py:363-370` 用 `out_dir` 构造 `FileDefinitionStore`；`stage_acceptance.py:224` 调用时带上 `out_dir=directory`。

**读侧（安装版 v2.44.0）**：`decode_control_ledger(records, limits=...)` **没有** `out_dir`/`definition_store` 参数，`decode_events` 起手 `Registry()` 空新建、定义只能来自事件内联数组 → 引用无法解析 → `candidate_storage.py` 抛 `missing or forward manifest reference`。

⇒ **同一份完好账本，新旧读取器结论相反。**

### R2（最严重，且与版本无关）单个工单不可读 → 整个工作区被冻结

`tools/icode_control.py`（create 前探测）：

```python
locator = stage_module().locator_path(workspace)
if not locator.parent.exists():                 # 本意只是问“要不要走 stage 流程”
    if stage_module().discover_stage_history(workspace) is not None:
        raise ControlError("stage: project locator directory missing; ...", gate_id="stage_gate")
    return _cmd_create_plain(args)
```

`tools/stage_acceptance.py:213-224`：解码失败直接 `reject()` 抛错；而"该工单是否带 stage 语义"的判定在 `:245`，**晚于**抛错。

⇒ **"我读不懂这个工单"** 被写成 **"我无法证明本工作区不是 stage 工程，因此拒绝一切建单"**。本例工单本应被判 `stage_history=False` 并跳过。

这一条是**真正该修的缺陷**：它让"版本漂移"从"某个工单不可读"升级为"整机无法建单"。

### R3 `recovery.action` 指向不存在的命令

`reject()` 把通用原因映射为 `action="repair_control_ledger"`，但实测 31 个子命令中**没有 `repair`**（也没有 `quarantine`）：

```
stage, resolve-ticket, create, create-next, candidate, check-outputs, validate, event, step,
artifact, inspection, operation, policy, trace, action-policy, transition, bind-execution-root,
metadata-update, index-write, index-update, migration, build-start, record-verification,
record-claim, record-skill-run, record-agent-spawn, record-agent-result, archive-manifest,
close-phase, reopen, snapshot
```

### R4 `tolerate` 逃逸通道对最常见的失败恒不生效（v2.46.2 仍未修）

`tools/stage_acceptance.py:191-195` 的白名单是**不带后缀**的短消息；`:244` 用**精确相等**比较：

```python
unproven = {"stage: stage discovery control ledger hash/schema/identity is damaged", ...}
...
if not tolerant or str(exc) not in unproven:
    raise
```

而 `reject()` 实际拼出的消息必带 `"; candidate storage: …"` → **恒不命中**。叠加 `tolerant` 仅对"正在创建的那个目录"生效（`:178`），对其它工单无效。

---

## 5. 实证（三组实验，均可复跑）

工具：`tools/diagnose_definition_skew.py`（见 §7）。

### 5.1 真实故障工单的结构

```
events: 121   refs: 9
  ref event#1  payload.candidate_tracking.current.index_manifest      index_manifest/16500833…
  ref event#1  payload.candidate_tracking.current.manifest            file_manifest/54abb2c5…   ← 报错所指
  ref event#1  payload.candidate_tracking.current.untracked_manifest  file_manifest/6af84f3e…
  ref event#69 payload.candidate_input.index_manifest                 index_manifest/16500833…
  ref event#69 payload.candidate_input.manifest                       file_manifest/2f0bf789…
  ref event#69 payload.candidate_input.untracked_manifest             file_manifest/da0b4493…
  ref event#89 payload.candidate_input.index_manifest                 index_manifest/16500833…
  ref event#89 payload.candidate_input.manifest                       file_manifest/2f0bf789…
  ref event#89 payload.candidate_input.untracked_manifest             file_manifest/da0b4493…
side store: 5 definition(s)
  file_manifest/2f0bf789… rows=3493 · 54abb2c5… rows=3491 · 6af84f3e… rows=0 · da0b4493… rows=2
  index_manifest/16500833… rows=3492
旧读取器(不传 definition_store) : FAILED  -> missing or forward manifest reference: 54abb2c5…
新读取器(传 definition_store)   : decodable  events=121
```

### 5.2 盘上定义全部自洽（反证"文件坏了"）

5 个 side 文件的**文件名 == `_manifest_digest_bytes(kind, canonical(rows))`**，含报错所指那一个。
（文件名不等于**文件字节**的 SHA256 是设计如此，见 §0。）

### 5.3 哈希链与内容完好（反证"账本被损坏"）

把 9 个引用按 side store 的 rows 展开后重算 `canonical_event_hash`：event#1/#69/#89 **全部与存储值匹配**；`previous_event_hash` **无断点**。
`event_hash` 覆盖的是**展开后（逻辑）事件**，与 `encode_event` 契约一致。

### 5.4 用仓库版 v2.46.2 直接读取（决定性验证）

```
read_metadata_readonly: SUCCESS
  ticket_id: <workspace>-32
  status   : completed
  stage_program: None | stage_binding: None
read_events: SUCCESS, events = 121
  hash mismatch: 无
  previous 断点: 无
  首/末事件: ticket_created / step_finished
```

⇒ **升版本即可解决，无需改动任何数据。**

---

## 6. 建议修复方案

### P0-A 用户侧立即恢复（已验证）

把控制面升级到**具备 `definition_store` 的版本**（仓内 ≥2.46.2 / commit `36bb1cc` 之后）。
升级后该工单原样可读，工作区解冻。**不要**手工改账本、不要删目录。

### P0-B 真正的代码修复：不可读工单不得冻结工作区（对应 R2）

`stage_acceptance.py:213-224`：解码失败时——
- 若该工单**无 stage 标记**（`stage_program`/`stage_binding` 皆空、事件无 `stage_control`）→ **记录 diagnostic 后 `continue`**，不得 `reject()`；
- 仅当**确有 stage 标记**时才 fail-closed（阶段证据不可信）。

同一原则适用于任何"逐个描述符探测"的循环：**"读不懂其中一个" ≠ "整个工作区不可信"**。

### P0-C 错误信息分层 + 可执行的 recovery（对应 R1 误导/R3）

- 区分三种原因并给不同 `reason`：
  1. 引用可由 **side store** 解析，但当前读取器不支持 → 提示 `upgrade control plane`（并带当前/所需版本号）；
  2. 账本内确实缺定义 → 提示 `migration`；
  3. 定义文件摘要不符 → 提示 `tampered`（已有 fail-closed）。
- 补 `quarantine --dir`（移到 `.icode_output/.quarantine/` + 索引标 `stale`）与 `repair --dir`（只读诊断）。本次现场就是手工执行 `quarantine` 流程，应产品化。

### P1 其它

- **R4**：`unproven` 改为前缀匹配（`any(str(exc).startswith(p) ...)`），并补单测。
- **错误里的行号**：`discovery.line` 应改名/注释为"读取进度行号"，避免把排查引向错误事件（本次即被误导）。
- **跨版本策略**：既然安装版必然滞后于仓版，建议在 `.icode_output/` 记录 `control_schema_version`，读取器遇到更高版本时**显式提示升级**而不是报"damaged"。
- **回归护栏**：保留 §7 的 pytest，防止 side store 能力被无意削弱。

---

## 7. 复跑工具（随本报告提交在仓内）

### 7.1 `tools/diagnose_definition_skew.py`

```bash
# 自证机制（无需真实工单）
py -3 tools/diagnose_definition_skew.py --selftest
#   [selftest] side files written: 3
#   [selftest] 旧读取器复现预期报错: missing or forward manifest reference: …
#   [selftest] 新读取器解析成功, manifest 已还原 1 行
#   [selftest] 篡改后正确拒绝: StorageError: corrupt manifest definition side file
#   [selftest] PASS

# 诊断任意工单目录
py -3 tools/diagnose_definition_skew.py --ticket <工单目录>
py -3 tools/diagnose_definition_skew.py --ticket <工单目录> --json
```

输出包含：事件数、每个引用的**事件序号 + 槽位路径 + kind + digest**、side store 文件及摘要自洽性、**旧读取器（不传 store）**与**新读取器（传 store）**的结果对照，最后给结论（可解析 / 需升级 / 需进一步定位）。

退出码：`0` 可解析；`1` 需关注。

### 7.2 `tests/test_definition_store_skew_contract.py`

```bash
py -3 -m pytest tests/test_definition_store_skew_contract.py -q    # 6 passed
```

| 用例 | 锁住什么 |
|---|---|
| `test_side_store_file_written_and_digest_addressed` | 定义写入内容寻址路径，事件只留引用 |
| `test_same_version_roundtrip_restores_rows` | 同版本往返可还原（功能护栏） |
| `test_reader_without_side_store_reports_missing_or_forward` | 旧读取器的失败签名（版本错配表征） |
| `test_error_message_is_misleading_while_definition_exists` | **R1 误导性**：报"missing"但定义就在盘上且摘要自洽 |
| `test_tampered_definition_is_rejected` | 内容寻址完整性 fail-closed |
| `test_inline_ledger_remains_readable_without_store` | 旧的内联账本仍可读（向后兼容） |

> 注意：测试里必须复用 `icode_control.storage_module()` 返回的同一模块实例，否则会拿到第二份 `StorageError` 类型，`pytest.raises` 对不上（已踩过）。

---

## 8. 代码索引（仓库版 v2.46.2）

| 文件 | 行 | 内容 | 关联 |
|---|---|---|---|
| `tools/candidate_storage.py` | 321-329 | 写侧：定义落 side store，事件留引用 | R1 |
| `tools/candidate_storage.py` | 293-300 | 读侧：`definition_store.load(...)` 解析引用 | R1 |
| `tools/candidate_storage.py` | 365 / 395 | `decode_events` / `decode_document` 的 `definition_store=` 参数（v2.44.0 **无此参数**） | R1 |
| `tools/icode_control.py` | 363-370 | `decode_control_ledger(..., out_dir=...)` 构造 `FileDefinitionStore` | R1 |
| `tools/icode_control.py` | 534+ | `FileDefinitionStore`（`load`/`save`，含摘要校验） | R1 |
| `tools/stage_acceptance.py` | 213-224 | 解码失败 → `reject("... damaged; candidate storage: ...")` | **R2** |
| `tools/stage_acceptance.py` | 245-259 | `stage_history` 判定（晚于 reject） | **R2** |
| `tools/stage_acceptance.py` | 191-195 / 244 | `unproven` 短消息集合 + 精确相等比较 | **R4** |
| `tools/stage_acceptance.py` | 178 | `tolerant` 仅匹配"正在创建的目录" | R4 |
| `tools/icode_control.py` | 3378-3385 | create 前的 stage 探测；`is not None` → 拒绝 | **R2** |

---

## 9. 明确不要做的事

1. **不要手改 `.ico_events.jsonl`**：哈希链改动会让其后全部失效；且本例账本**本就完好**，改它等于破坏证据。
2. **不要删除工单目录**：内容有效，删了才真丢。
3. **不要把 `discovery.line` 当故障行号**：它只是读取进度。
4. **不要因为报错说 "missing" 就去补数据**：先跑 `diagnose_definition_skew.py --ticket`，确认是"版本不支持"还是"真的缺"。

---

## 10. 期望行为（验收口径）

| # | 验收点 |
|---|---|
| 1 | 存在"由较新版本写入、当前读取器不支持"的工单时，`create` **仍然成功**，并 WARN 指明该工单被跳过且建议升级 |
| 2 | 只有**确带 stage 标记**且不可读的工单才允许 fail-closed，且错误必须给出**可执行**动作（`repair`/`quarantine` 存在且幂等） |
| 3 | 错误信息能区分：`需要升级`（side store 存在但读取器不支持）/ `账本内缺定义` / `定义被篡改` |
| 4 | `unproven` 白名单前缀匹配生效，有单测锁定 |
| 5 | side store 能力有回归护栏（§7.2 六个用例全绿）；旧内联账本仍可读 |
| 6 | `diagnose_definition_skew.py --ticket` 对一份真实 side-store 工单输出"旧读取器 FAILED / 新读取器 decodable"，退出码符合约定 |