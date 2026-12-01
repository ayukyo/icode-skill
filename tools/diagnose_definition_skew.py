#!/usr/bin/env python3
"""诊断:账本使用了 content-addressed manifest side store,而当前读取器能否解析。

背景(见 docs/stage-discovery-workspace-blocker-2026-12-01.md):
自 commit 36bb1cc 起,控制面把体积较大的 candidate manifest 从事件内联数组
改为「首次写入 .ico_storage/definitions/<kind>/<sha256>.json,事件内只留
{"$icode_manifest_ref": {...}} 引用」。decode 侧必须通过
`decode_control_ledger(records, out_dir=...)` 传入目录才能构造
FileDefinitionStore 并解析这些引用;未传 out_dir 的旧读取器会报
`missing or forward manifest reference`,并且会把整个工作区的建单冻结
(stage discovery 把它当成工作区不可信)。

用法:
    python tools/diagnose_definition_skew.py --ticket <工单目录>
    python tools/diagnose_definition_skew.py --ticket <目录> --json
    python tools/diagnose_definition_skew.py --selftest

--selftest 在临时目录里合成一个「定义仅存在于 side store」的最小账本,自证:
①不传 definition_store 时复现旧读取器的报错签名;
②传 definition_store 时当前读取器能解析并还原 rows;
③定义文件被篡改时必须 fail-closed。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = "$icode_manifest_ref"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def storage():
    return _load("diag_candidate_storage", ROOT / "tools/candidate_storage.py")


def control():
    return _load("diag_icode_control", ROOT / "tools/icode_control.py")


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True,
                   separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


# ---------------------------------------------------------------- diagnostics

def collect_refs(node, path=None, out=None):
    """递归找出所有 manifest 引用槽位。"""
    path = list(path or [])
    out = out if out is not None else []
    if isinstance(node, dict):
        if set(node) == {MARKER} and isinstance(node[MARKER], dict):
            ref = node[MARKER]
            out.append({"path": ".".join(str(p) for p in path),
                        "kind": ref.get("kind"),
                        "sha256": ref.get("sha256")})
            return out
        for key, value in node.items():
            collect_refs(value, path + [key], out)
    elif isinstance(node, list):
        for idx, value in enumerate(node):
            collect_refs(value, path + ["[%d]" % idx], out)
    return out


def events_path_of(ticket_dir: Path) -> Path:
    candidate = ticket_dir / ".ico_events.jsonl"
    return candidate if candidate.is_file() else ticket_dir / "ico_events.jsonl"


def scan_side_store(ticket_dir: Path):
    """枚举 .ico_storage/definitions/<kind>/*.json,并用内容寻址校验文件名。"""
    cs = storage()
    base = ticket_dir / ".ico_storage" / "definitions"
    found = {}
    if not base.is_dir():
        return found
    for kind_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        kind = "index_manifest" if kind_dir.name == "index_manifest" else "file_manifest"
        for path in sorted(kind_dir.glob("*.json")):
            try:
                rows = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:                      # 诊断需继续
                found[(kind, path.stem)] = {"path": str(path), "error": str(exc)}
                continue
            digest = cs._manifest_digest_bytes(kind, cs._canonical(rows))
            found[(kind, path.stem)] = {
                "path": str(path),
                "rows": len(rows) if isinstance(rows, list) else -1,
                "name_matches_digest": digest == path.stem,
                "content_digest": digest,
            }
    return found


def diagnose(ticket_dir: Path) -> dict:
    cs = storage()
    events_file = events_path_of(ticket_dir)
    report = {
        "ticket_dir": str(ticket_dir),
        "events_file": str(events_file),
        "ok": False,
    }
    if not events_file.is_file():
        report["error"] = "未找到 .ico_events.jsonl"
        return report

    raw = [json.loads(line) for line in
           events_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    report["events"] = len(raw)

    refs = []
    for idx, record in enumerate(raw, start=1):
        for ref in collect_refs(record.get("value", record)):
            ref["event"] = idx
            refs.append(ref)
    report["refs"] = refs

    side = scan_side_store(ticket_dir)
    report["side_store"] = {"%s/%s" % (kind, sha): info
                            for (kind, sha), info in side.items()}
    report["unresolved_refs"] = [r for r in refs
                                 if (r["kind"], r["sha256"]) not in side]
    report["tampered_definitions"] = ["%s/%s" % (kind, sha)
                                      for (kind, sha), info in side.items()
                                      if not info.get("name_matches_digest", True)]

    # 旧读取器签名:不传 definition_store
    old_error = None
    try:
        cs.decode_events(raw, logical_event_validator=lambda event, prior: True,
                         limits=cs.StorageLimits())
    except Exception as exc:
        old_error = "%s: %s" % (type(exc).__name__, exc)
    report["without_side_store"] = "decodable" if old_error is None else "FAILED"
    report["without_side_store_error"] = old_error

    # 新读取器:传 definition_store
    new_error, decoded = None, 0
    try:
        ledger = cs.decode_events(
            raw, logical_event_validator=lambda event, prior: True,
            limits=cs.StorageLimits(),
            definition_store=control().FileDefinitionStore(ticket_dir))
        decoded = len(ledger.events)
    except Exception as exc:
        new_error = "%s: %s" % (type(exc).__name__, exc)
    report["with_side_store"] = "decodable" if new_error is None else "FAILED"
    report["with_side_store_error"] = new_error
    report["with_side_store_events"] = decoded

    report["ok"] = (new_error is None and not report["unresolved_refs"]
                    and not report["tampered_definitions"])
    return report


def _print_report(report: dict) -> None:
    print("ticket      : %s" % report["ticket_dir"])
    print("events      : %s  refs: %d" % (report.get("events"), len(report.get("refs", []))))
    for ref in report.get("refs", []):
        print("  ref event#%s %s  %s/%s…" % (
            ref["event"], ref["path"], ref["kind"], str(ref["sha256"])[:16]))
    side = report.get("side_store", {})
    print("side store  : %d definition(s)" % len(side))
    for key, info in side.items():
        flag = "" if info.get("name_matches_digest", True) else "  <== 文件名与内容摘要不符!"
        print("  %s… rows=%s%s" % (key[:24], info.get("rows"), flag))
    print("旧读取器(不传 definition_store) : %s" % report.get("without_side_store"))
    if report.get("without_side_store_error"):
        print("  -> %s" % report["without_side_store_error"])
    print("新读取器(传 definition_store)   : %s  events=%s" % (
        report.get("with_side_store"), report.get("with_side_store_events")))
    if report.get("with_side_store_error"):
        print("  -> %s" % report["with_side_store_error"])
    if report.get("unresolved_refs"):
        print("未解析引用: %d" % len(report["unresolved_refs"]))
    if report.get("tampered_definitions"):
        print("摘要不符的定义: %s" % report["tampered_definitions"])

    print("")
    print("诊断:")
    if report.get("ok"):
        print("  当前读取器可解析该账本(已具备 side store 支持)。")
    elif (report.get("without_side_store") == "FAILED"
          and report.get("with_side_store") == "decodable"):
        print("  该账本由较新控制面写入(side store),旧读取器无法解析、新读取器可以。")
        print("  处置:升级控制面到具备 definition_store 的版本后即可读取,无需改动账本。")
    elif report.get("with_side_store") == "FAILED":
        print("  连当前读取器也无法解析,需按 docs 报告进一步定位(可能缺定义或被篡改)。")


# ------------------------------------------------------------------ selftest

def _fixture_snapshot(rows):
    """构造能通过 _valid_snapshot 的完整候选快照(15 键)。

    只有整字典恰好等于 _SNAPSHOT_KEYS 时,walk() 才会走 slot() 并把 manifest
    数组外置到 side store;少一个键就退化成内联。
    """
    ctl = control()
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


def selftest() -> int:
    cs, ctl = storage(), control()
    rows = [{"path": "a.py", "kind": "file", "mode": "100644",
             "sha256": "4" * 64, "size": 1, "git_oid": "5" * 40}]
    logical_event = {
        "event_id": "00000000-0000-0000-0000-000000000001",
        "ticket_id": "diag-selftest",
        "event_type": "candidate_captured",
        "previous_event_hash": "0" * 64,
        "payload": {"candidate_tracking": {"current": _fixture_snapshot(rows)}},
    }
    with tempfile.TemporaryDirectory(prefix="definition-skew-") as tmp:
        ticket = Path(tmp)
        envelope, _registry = cs.encode_event(
            logical_event, committed_registry=cs.Registry(),
            definition_store=ctl.FileDefinitionStore(ticket))
        side_files = list((ticket / ".ico_storage" / "definitions").rglob("*.json"))
        print("[selftest] side files written: %d" % len(side_files))
        assert side_files, "side store 未写出定义"
        assert json.loads(side_files[0].read_text(encoding="utf-8")) == rows, \
            "side store 内容与原始 rows 不一致"

        # ① 旧读取器签名
        try:
            cs.decode_events([envelope], logical_event_validator=lambda e, p: True,
                             limits=cs.StorageLimits())
        except cs.StorageError as exc:
            assert "missing or forward manifest reference" in str(exc), str(exc)
            print("[selftest] 旧读取器复现预期报错: %s" % exc)
        else:
            raise AssertionError("不传 definition_store 竟然解码成功,版本假设不成立")

        # ② 新读取器可解析
        ledger = cs.decode_events(
            [envelope], logical_event_validator=lambda e, p: True,
            limits=cs.StorageLimits(),
            definition_store=ctl.FileDefinitionStore(ticket))
        restored = ledger.events[0]["payload"]["candidate_tracking"]["current"]["manifest"]
        assert restored == rows, "展开结果与原始 rows 不一致"
        print("[selftest] 新读取器解析成功, manifest 已还原 %d 行" % len(restored))

        # ③ 篡改必须 fail-closed
        path = side_files[0]
        original = path.read_text(encoding="utf-8")
        path.write_text(json.dumps([dict(rows[0], size=999)]), encoding="utf-8")
        try:
            cs.decode_events([envelope], logical_event_validator=lambda e, p: True,
                             limits=cs.StorageLimits(),
                             definition_store=ctl.FileDefinitionStore(ticket))
        except Exception as exc:
            print("[selftest] 篡改后正确拒绝: %s: %s" % (type(exc).__name__, exc))
        else:
            raise AssertionError("定义被篡改却仍解码成功")
        finally:
            path.write_text(original, encoding="utf-8")

    print("")
    print("[selftest] PASS")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="诊断 manifest side store 与读取器版本错配")
    parser.add_argument("--ticket", help="工单目录(含 .ico_events.jsonl)")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--selftest", action="store_true", help="合成账本自证")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.ticket:
        parser.error("需要 --ticket 或 --selftest")

    report = diagnose(Path(args.ticket).resolve())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report)
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())