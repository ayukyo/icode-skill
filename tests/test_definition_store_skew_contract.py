"""Manifest side store 的向前兼容契约（版本错配不是数据损坏）。

自 36bb1cc 起，控制面把体积较大的 candidate manifest 从"事件内联数组"改为
"内容寻址 side store + 事件内留 `$icode_manifest_ref` 引用"：
首次写入 `.ico_storage/definitions/<kind>/<sha256>.json`，账本里只留引用。

本测试锁定三件事：
1. 同一版本内 side store 写入 → 读取可完整还原（功能回归护栏）；
2. **不传 definition_store 的旧读取器**会报
   `missing or forward manifest reference` —— 这是版本错配的表征，
   并且此时 side store **明明就在盘上、摘要也匹配**（信息误导，见 docs 报告 R2）；
3. 定义文件被篡改时必须 fail-closed（内容寻址完整性）。

背景与影响面见 docs/stage-discovery-workspace-blocker-2026-12-01.md。
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MARKER = "$icode_manifest_ref"


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ctl():
    return _load("skew_icode_control", ROOT / "tools/icode_control.py")


@pytest.fixture(scope="module")
def cs(ctl):
    """复用 icode_control 自己加载的 storage 模块实例。

    若另起模块名加载 candidate_storage，会得到第二份 StorageError 类型，
    pytest.raises 与 FileDefinitionStore 抛出的异常就对不上（曾踩过）。
    """
    return ctl.storage_module()


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":"), allow_nan=False)
                          .encode()).hexdigest()


def _snapshot(ctl, rows):
    """整字典必须恰好等于 _SNAPSHOT_KEYS，walk() 才会把 manifest 外置。"""
    candidate = ctl.candidate_module()
    value = dict(
        version=1,
        identity=dict(common_git_dir=str(ROOT / ".git"), checkout_realpath=str(ROOT),
                      object_format="sha1", common_git_device=1, common_git_inode=1,
                      checkout_device=1, checkout_inode=1),
        base="1" * 40, head="2" * 40, head_tree="3" * 40,
        code_files=["a.py"], scope_contract=None, inspection_scope={},
        excluded_side_effects=[],
        control_artifact_exclusions=list(candidate.CONTROL_DIRS),
        manifest=rows,
        index_manifest=[dict(path="a.py", mode="100644", oid="5" * 40)],
        untracked_manifest=[],
    )
    keys = ("identity", "base", "code_files", "scope_contract", "inspection_scope",
            "excluded_side_effects", "control_artifact_exclusions", "manifest")
    value["content_id"] = _digest({k: value[k] for k in keys})
    value["candidate_id"] = _digest(value)
    return value


ROWS = [{"path": "a.py", "kind": "file", "mode": "100644",
         "sha256": "4" * 64, "size": 1, "git_oid": "5" * 40}]


def _encode(cs, ctl, ticket):
    logical_event = {
        "event_id": "00000000-0000-0000-0000-000000000001",
        "ticket_id": "skew-contract",
        "event_type": "candidate_captured",
        "previous_event_hash": "0" * 64,
        "payload": {"candidate_tracking": {"current": _snapshot(ctl, ROWS)}},
    }
    envelope, registry = cs.encode_event(
        logical_event, committed_registry=cs.Registry(),
        definition_store=ctl.FileDefinitionStore(ticket))
    return envelope, registry


def _decode(cs, ctl, envelope, ticket, *, with_store):
    return cs.decode_events(
        [envelope], logical_event_validator=lambda event, prior: True,
        limits=cs.StorageLimits(),
        definition_store=ctl.FileDefinitionStore(ticket) if with_store else None)


def test_side_store_file_written_and_digest_addressed(cs, ctl, tmp_path):
    _encode(cs, ctl, tmp_path)
    files = sorted((tmp_path / ".ico_storage" / "definitions").rglob("*.json"))
    assert files, "side store 未写出定义文件"
    for path in files:
        rows = json.loads(path.read_text(encoding="utf-8"))
        kind = path.parent.name
        assert cs._manifest_digest_bytes(kind, cs._canonical(rows)) == path.stem, \
            "side store 文件名必须是内容寻址摘要"
    # 事件里只应留下引用，不应内联整份 rows
    envelope, _ = _encode(cs, ctl, tmp_path)
    assert MARKER in json.dumps(envelope), "事件应保留 $icode_manifest_ref 引用"


def test_same_version_roundtrip_restores_rows(cs, ctl, tmp_path):
    envelope, _ = _encode(cs, ctl, tmp_path)
    ledger = _decode(cs, ctl, envelope, tmp_path, with_store=True)
    restored = ledger.events[0]["payload"]["candidate_tracking"]["current"]["manifest"]
    assert restored == ROWS


def test_reader_without_side_store_reports_missing_or_forward(cs, ctl, tmp_path):
    """旧读取器（无 definition_store）的失败签名 —— 版本错配的表征。"""
    envelope, _ = _encode(cs, ctl, tmp_path)
    with pytest.raises(cs.StorageError) as info:
        _decode(cs, ctl, envelope, tmp_path, with_store=False)
    assert "missing or forward manifest reference" in str(info.value)


def test_error_message_is_misleading_while_definition_exists(cs, ctl, tmp_path):
    """R2：报错说"缺失/前向"，但定义就在盘上且摘要匹配 —— 诊断误导。

    该断言同时锁住两件事：旧读取器会失败；而失败原因不是数据缺失，
    因此"手工改账本"是错误的处置方向，正确方向是升级读取器。
    """
    envelope, _ = _encode(cs, ctl, tmp_path)
    files = sorted((tmp_path / ".ico_storage" / "definitions").rglob("*.json"))
    assert files, "前置条件：side store 必须已写出定义"

    with pytest.raises(cs.StorageError) as info:
        _decode(cs, ctl, envelope, tmp_path, with_store=False)
    message = str(info.value)
    assert "missing or forward manifest reference" in message

    # 定义确实存在且摘要自洽 —— 反证"missing"
    for path in files:
        rows = json.loads(path.read_text(encoding="utf-8"))
        assert cs._manifest_digest_bytes(path.parent.name, cs._canonical(rows)) == path.stem
    # 用带 store 的读取器一次成功 —— 反证"数据不可恢复"
    assert len(_decode(cs, ctl, envelope, tmp_path, with_store=True).events) == 1


def test_tampered_definition_is_rejected(cs, ctl, tmp_path):
    envelope, _ = _encode(cs, ctl, tmp_path)
    path = sorted((tmp_path / ".ico_storage" / "definitions").rglob("*.json"))[0]
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["size"] = 999
    path.write_text(json.dumps(rows), encoding="utf-8")

    with pytest.raises(cs.StorageError) as info:
        _decode(cs, ctl, envelope, tmp_path, with_store=True)
    assert "corrupt manifest definition" in str(info.value)


def test_inline_ledger_remains_readable_without_store(cs, ctl, tmp_path):
    """向后兼容：不启用 side store 时仍按内联数组写入/读取。"""
    logical_event = {
        "event_id": "00000000-0000-0000-0000-000000000002",
        "ticket_id": "skew-contract-inline",
        "event_type": "candidate_captured",
        "previous_event_hash": "0" * 64,
        "payload": {"candidate_tracking": {"current": _snapshot(ctl, ROWS)}},
    }
    envelope, _ = cs.encode_event(logical_event, committed_registry=cs.Registry())
    assert not (tmp_path / ".ico_storage").exists(), "未传 store 时不应产生 side file"
    ledger = _decode(cs, ctl, envelope, tmp_path, with_store=False)
    restored = ledger.events[0]["payload"]["candidate_tracking"]["current"]["manifest"]
    assert restored == ROWS