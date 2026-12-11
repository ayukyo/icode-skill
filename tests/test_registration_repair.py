"""Repair is opt-in, export-scoped and never rewrites unmanaged servers."""
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def doctor_module():
    spec = importlib.util.spec_from_file_location("test_registration_repair", ROOT / "tools/mcp_doctor.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


repair = doctor_module()


def make_node(root: Path, version: str) -> tuple[Path, Path]:
    node_dir = root / version
    node = node_dir / "node.exe"
    node.parent.mkdir(parents=True)
    node.write_bytes(b"MZ fixture")
    npx = node_dir / "node_modules" / "npm" / "bin" / "npx-cli.js"
    npx.parent.mkdir(parents=True)
    npx.write_text("// fixture", encoding="utf-8")
    return node, npx


def make_package(root: Path) -> Path:
    entrypoint = root / "pkg" / "dist" / "index.js"
    entrypoint.parent.mkdir(parents=True)
    entrypoint.write_text("// fixture", encoding="utf-8")
    return entrypoint


def write_json(path: Path, value: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def node_entry(node: Path, npx: Path, entrypoint: Path) -> dict:
    return {
        "command": str(node),
        "args": [str(npx), "-y", str(entrypoint)],
        "env": {"PATH": str(node.parent) + os.pathsep + "C:\\Windows\\system32"},
    }


def test_rewrite_rebases_command_args_and_env(tmp_path):
    old_node, old_npx = make_node(tmp_path, "old")
    new_node, new_npx = make_node(tmp_path, "new")
    entrypoint = make_package(tmp_path)
    entry = node_entry(old_node, old_npx, entrypoint)

    rewritten, changes = repair.rewrite_entry(entry, str(new_node), str(new_npx), system="windows")

    assert rewritten["command"] == str(new_node)
    assert rewritten["args"][0] == str(new_npx)
    assert rewritten["env"]["PATH"].startswith(str(new_node.parent) + os.pathsep)
    assert set(changes) == {"command", "args", "env"}
    assert entry["command"] == str(old_node), "the source entry must not be mutated"


def test_windows_spelling_is_rebased_on_any_host(monkeypatch):
    """CI may run on POSIX while the host under repair is Windows."""
    monkeypatch.setattr(repair.diagnostics, "_entry_status", lambda entry, windows: "static_ok")
    entry = {
        "command": r"C:\node\old\node.exe",
        "args": [r"C:\node\old\node_modules\npm\bin\npx-cli.js", "-y", "pkg"],
        "env": {"PATH": r"C:\node\old;C:\Windows\system32"},
    }
    rewritten, changes = repair.rewrite_entry(
        entry, r"C:\node\new\node.exe", None, system="windows")
    assert rewritten["command"] == r"C:\node\new\node.exe"
    assert rewritten["args"][0] == r"C:\node\new\node_modules\npm\bin\npx-cli.js"
    assert rewritten["env"]["PATH"] == r"C:\node\new;C:\Windows\system32"
    assert set(changes) == {"command", "args", "env"}


def test_rewrite_rejects_a_missing_package_entrypoint(tmp_path):
    old_node, old_npx = make_node(tmp_path, "old")
    new_node, new_npx = make_node(tmp_path, "new")
    entry = node_entry(old_node, old_npx, tmp_path / "pkg" / "missing.js")

    with pytest.raises(repair.RepairError) as error:
        repair.rewrite_entry(entry, str(new_node), str(new_npx), system="windows")
    assert error.value.code == "stale_entrypoint"


def test_rewrite_skips_entries_without_a_node_reference(tmp_path):
    entry = {"command": sys.executable, "args": [str(tmp_path / "server.py")]}
    (tmp_path / "server.py").write_text("# fixture", encoding="utf-8")
    with pytest.raises(repair.RepairError) as error:
        repair.rewrite_entry(entry, sys.executable, None)
    assert error.value.code == "no_node_reference"


def test_repair_writes_managed_entry_backs_up_and_leaves_unmanaged(tmp_path):
    old_node, old_npx = make_node(tmp_path, "old")
    new_node, new_npx = make_node(tmp_path, "new")
    entrypoint = make_package(tmp_path)
    managed = node_entry(tmp_path / "gone" / "node.exe", old_npx, entrypoint)
    unmanaged = {"command": sys.executable, "args": ["-c", "pass"]}
    config = write_json(tmp_path / "host.json", {"mcpServers": {
        "managed": managed, "unmanaged": unmanaged}})
    entries = tmp_path / "entries"
    write_json(entries / "managed.json", node_entry(old_node, old_npx, entrypoint))

    result = repair.apply_repairs(config, entries, node=str(new_node), npx=str(new_npx), system="windows")

    row = result["rows"][0]
    assert row["action"] == "repaired" and row["before"] == "command_not_found"
    data = json.loads(config.read_text(encoding="utf-8"))
    assert data["mcpServers"]["managed"]["command"] == str(new_node)
    assert data["mcpServers"]["unmanaged"] == unmanaged
    exported = json.loads((entries / "managed.json").read_text(encoding="utf-8"))
    assert exported["command"] == str(new_node)
    assert exported["_meta"]["host_os"] == "windows"
    assert list(tmp_path.glob("host.json.bak.*")), "repair must leave a backup"


def test_plan_is_read_only_and_reports_the_repair(tmp_path):
    old_node, old_npx = make_node(tmp_path, "old")
    new_node, new_npx = make_node(tmp_path, "new")
    entrypoint = make_package(tmp_path)
    entry = node_entry(old_node, old_npx, entrypoint)
    config = write_json(tmp_path / "host.json", {"mcpServers": {
        "demo": node_entry(tmp_path / "gone" / "node.exe", old_npx, entrypoint)}})
    entries = tmp_path / "entries"
    write_json(entries / "demo.json", entry)
    before = config.read_bytes()

    result = repair.plan_repairs(config, entries, node=str(new_node), npx=str(new_npx), system="windows")

    assert result["summary"]["repair"] == 1 and result["read_only"] is True
    assert config.read_bytes() == before
    assert not list(tmp_path.glob("host.json.bak.*"))


def test_unmanaged_and_missing_names_are_skipped_not_failed(tmp_path):
    node, npx = make_node(tmp_path, "node")
    entrypoint = make_package(tmp_path)
    entry = node_entry(node, npx, entrypoint)
    config = write_json(tmp_path / "host.json", {"mcpServers": {"demo": entry}})
    entries = tmp_path / "entries"
    write_json(entries / "demo.json", entry)
    write_json(entries / "absent.json", entry)

    result = repair.plan_repairs(config, entries, names=["demo", "absent", "unknown"],
                         node=str(node), npx=str(npx), system="windows")
    rows = {row["name"]: row for row in result["rows"]}

    assert rows["demo"]["action"] == "unchanged"
    assert rows["absent"]["action"] == "skipped" and rows["absent"]["reason"] == "not_registered"
    assert rows["unknown"]["action"] == "skipped" and rows["unknown"]["reason"] == "unmanaged"
    assert result["summary"]["failed"] == 0


def test_failed_rewrite_does_not_touch_the_host(tmp_path):
    old_node, old_npx = make_node(tmp_path, "old")
    new_node, new_npx = make_node(tmp_path, "new")
    entry = node_entry(old_node, old_npx, tmp_path / "pkg" / "missing.js")
    config = write_json(tmp_path / "host.json", {"mcpServers": {
        "demo": node_entry(tmp_path / "gone" / "node.exe", old_npx, tmp_path / "pkg" / "missing.js")}})
    entries = tmp_path / "entries"
    write_json(entries / "demo.json", entry)
    before = config.read_bytes()

    result = repair.apply_repairs(config, entries, node=str(new_node), npx=str(new_npx), system="windows")

    assert result["rows"][0]["action"] == "failed"
    assert result["rows"][0]["reason"] == "stale_entrypoint"
    assert config.read_bytes() == before
    assert not list(tmp_path.glob("host.json.bak.*"))


def test_selected_unchanged_entry_can_be_probed_without_writing(tmp_path, monkeypatch):
    node, npx = make_node(tmp_path, "node")
    entrypoint = make_package(tmp_path)
    entry = node_entry(node, npx, entrypoint)
    config = write_json(tmp_path / "host.json", {"mcpServers": {"demo": entry}})
    entries = tmp_path / "entries"
    write_json(entries / "demo.json", entry)
    before = config.read_bytes()
    monkeypatch.setattr(repair, "_probe_entry", lambda entry, timeout=12.0: "ok")

    result = repair.apply_repairs(config, entries, names=["demo"], node=str(node),
                          npx=str(npx), probe=True, system="windows")

    assert result["summary"]["probed"] == 1
    probed = [row for row in result["rows"] if row["action"] == "probed"]
    assert probed == [{"name": "demo", "action": "probed", "before": "static_ok", "probe": "ok"}]
    assert config.read_bytes() == before


def test_doctor_requires_an_explicit_fix_opt_in(tmp_path, capsys):
    doctor = ROOT / "tools/mcp_doctor.py"
    spec = importlib.util.spec_from_file_location("doctor_fix_flags", doctor)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(SystemExit) as error:
        module.main(["--probe"])
    assert error.value.code == 2
    with pytest.raises(SystemExit):
        module.main(["--only", "demo"])
    capsys.readouterr()
