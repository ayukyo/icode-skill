#!/usr/bin/env python3
"""Offline MCP registration, core-installation and recorded gate diagnostics.

Read-only by default. ``--fix`` is explicit and only repairs servers that have
an ICODE-managed export entry. A repair takes the exported launch entry and
re-points its Node executable and Node-derived paths at the runtime this host
resolves now; package paths and the entry shape are otherwise preserved.

Repair safety:
- only names present in ``--entries-dir`` are managed; other servers are never
  rewritten, removed or used as a repair template;
- every host write is preceded by a timestamped backup, written atomically and
  re-read before it is reported as repaired;
- a rewritten entry must still classify as ``static_ok``;
- Codex is written through ``codex mcp`` only, never by editing its TOML.

Privacy: reports contain server names, field names and classification codes
only. Command lines, argument values, environment values and subprocess output
are never copied into a report.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import platform
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp/_lib"))
import claude_registry  # noqa: E402
import environment_diagnostics as diagnostics  # noqa: E402
from environment_diagnostics import compare_installation, diagnose_registration, runtime_inventory, summarize_gates  # noqa: E402
from find_node import find_node_npx  # noqa: E402

SERVER_NAME = diagnostics.SERVER_NAME
MAX_SERVERS = 100
NODE_NAMES = frozenset({"node", "node.exe"})
COMPARE_KEYS = ("command", "args", "env", "cwd")
CREATE_NO_WINDOW = 0x08000000


class RepairError(RuntimeError):
    """Classification code for an entry that cannot be repaired safely."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _windows(system=None) -> bool:
    return (system or ("windows" if os.name == "nt" else "posix")).lower() in {
        "windows", "win32", "nt"}


def _basename(value: str) -> str:
    return value.replace("\\", "/").rsplit("/", 1)[-1].lower()


def _absolute_like(value: str, windows: bool) -> bool:
    if windows:
        return bool(re.match(r"^[A-Za-z]:[\\/]", value)) or value.startswith("\\\\")
    return value.startswith("/")


def _canon(value: str, windows: bool) -> str:
    """Compare paths in one spelling: forward slashes, case-insensitive on Windows."""
    value = value.replace("\\", "/") if windows else value
    return value.lower() if windows else value


def _dirname(value: str, windows: bool) -> str:
    """Parent directory in the same spelling as the entry, not the host OS."""
    separator = "\\" if windows else "/"
    text = value.replace("/", "\\") if windows else value
    return text.rsplit(separator, 1)[0] if separator in text else ""


def _same_path(left: str, right: str, windows: bool) -> bool:
    return _canon(left, windows) == _canon(right, windows)


def _under(value: str, directory: str, windows: bool) -> bool:
    if not isinstance(value, str) or not directory:
        return False
    normalized, root = _canon(value, windows), _canon(directory, windows).rstrip("/")
    return normalized == root or normalized.startswith(root + "/")


def _rebase(value: str, old_dir: str, new_dir: str, windows: bool) -> str | None:
    """Return ``value`` re-rooted from ``old_dir`` to ``new_dir``, else None."""
    if not _under(value, old_dir, windows):
        return None
    root = _canon(old_dir, windows).rstrip("/")
    rest = _canon(value, windows)[len(root):].lstrip("/")
    if not rest:
        return new_dir
    separator = "\\" if windows else "/"
    return new_dir.rstrip("/\\") + separator + rest.replace("/", separator)


def resolve_node(node: str | None = None, npx: str | None = None) -> tuple[str, str | None]:
    """Resolve the host's current Node runtime, or accept an explicit override."""
    if node:
        candidate = str(Path(node).expanduser().absolute())
        if not Path(candidate).is_file():
            raise RepairError("node_not_found")
        return candidate, npx or _npx_for(candidate)
    found_node, found_npx = find_node_npx()
    if not found_node or not Path(found_node).is_file():
        raise RepairError("node_not_found")
    return found_node, found_npx or _npx_for(found_node)


def _npx_for(node: str) -> str | None:
    """Locate npm's npx-cli.js next to the resolved node without guessing packages."""
    node_dir = os.path.dirname(node)
    candidates = (
        os.path.join(node_dir, "node_modules", "npm", "bin", "npx-cli.js"),
        os.path.join(node_dir, "..", "lib", "node_modules", "npm", "bin", "npx-cli.js"),
        os.path.join(node_dir, "..", "node_modules", "npm", "bin", "npx-cli.js"),
    )
    for candidate in candidates:
        if os.path.isfile(candidate):
            return os.path.normpath(candidate)
    return None


def _rewrite_env(env: dict, old_dir: str, new_dir: str, windows: bool) -> list[str]:
    changed = []
    for key, value in list(env.items()):
        if not isinstance(value, str):
            continue
        if key.upper() == "PATH":
            separator = ";" if windows else os.pathsep
            parts = value.split(separator)
            rebased = [_rebase(part, old_dir, new_dir, windows) or part for part in parts]
            if rebased != parts:
                env[key] = separator.join(rebased)
                changed.append("env")
        else:
            rebased = _rebase(value, old_dir, new_dir, windows)
            if rebased is not None:
                env[key] = rebased
                changed.append("env")
    return changed


def _rewrite_args(args: list, old_dir: str, new_dir: str, npx: str | None, windows: bool) -> list[str]:
    changed = []
    for index, value in enumerate(args):
        if not isinstance(value, str):
            continue
        rebased = _rebase(value, old_dir, new_dir, windows)
        if rebased is None:
            continue
        # Keep npm's runner on the package that ships with the resolved Node.
        if _basename(rebased) == "npx-cli.js" and npx and not os.path.isfile(rebased):
            rebased = npx
        if rebased != value:
            args[index] = rebased
            changed.append("args")
    return changed


def rewrite_entry(entry: dict, node: str, npx: str | None = None, *, system: str | None = None) -> tuple[dict, list[str]]:
    """Re-root one exported entry onto ``node``.

    Raises ``RepairError`` when the entry has no Node reference to rebase, or
    when the rewritten entry no longer classifies as ``static_ok``.
    """
    windows = _windows(system)
    if not isinstance(entry, dict):
        raise RepairError("invalid_entry")
    rewritten = copy.deepcopy(entry)
    changes: list[str] = []
    command = rewritten.get("command")
    old_dir = None
    if isinstance(command, str) and _basename(command) in NODE_NAMES:
        if _absolute_like(command, windows):
            old_dir = _dirname(command, windows)
            if not _same_path(command, node, windows):
                rewritten["command"] = node
                changes.append("command")
        else:
            # A bare ``node`` is resolved through the host PATH at launch; pin it
            # to the runtime this repair resolved so the entry stops depending
            # on a PATH the host may not provide.
            rewritten["command"] = node
            changes.append("command")
            old_dir = _dirname(node, windows)
    if old_dir is None:
        raise RepairError("no_node_reference")

    new_dir = _dirname(node, windows)
    args = rewritten.get("args")
    if isinstance(args, list):
        changes.extend(_rewrite_args(args, old_dir, new_dir, npx, windows))
    env = rewritten.get("env")
    if isinstance(env, dict):
        changes.extend(_rewrite_env(env, old_dir, new_dir, windows))

    fallback = rewritten.get("_fallback")
    if isinstance(fallback, dict):
        try:
            nested, _ = rewrite_entry(fallback, node, npx, system=system)
        except RepairError:
            nested = None
        if nested is not None:
            rewritten["_fallback"] = nested

    status = diagnostics._entry_status(rewritten, windows)
    if status != "static_ok":
        raise RepairError(status)
    return rewritten, sorted(set(changes))


def _read_host(path: Path) -> dict:
    """Read a JSON mcpServers block or a Codex TOML mcp_servers block."""
    raw = diagnostics._read_bytes(path).decode("utf-8-sig")
    if Path(path).suffix.lower() == ".toml":
        if diagnostics.tomllib is None:
            raise RepairError("toml_parser_unavailable")
        data = diagnostics.tomllib.loads(raw)
        servers = data.get("mcp_servers")
    else:
        data = json.loads(raw)
        servers = data.get("mcpServers")
    if not isinstance(data, dict):
        raise RepairError("invalid_config")
    if servers is not None and not isinstance(servers, dict):
        raise RepairError("invalid_config")
    return servers or {}


def _read_exports(entries_dir: Path) -> dict[str, Path]:
    exports: dict[str, Path] = {}
    if not entries_dir.exists():
        return exports
    if entries_dir.is_symlink() or not entries_dir.is_dir():
        raise RepairError("invalid_entries_directory")
    for path in sorted(entries_dir.glob("*.json")):
        exports[path.stem] = path
        if len(exports) > MAX_SERVERS:
            raise RepairError("inventory_limit")
    return exports


def _backup(path: Path) -> Path:
    """Copy a config beside itself; never overwrite an earlier backup."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.bak.{stamp}.{os.getpid()}")
    shutil.copy2(path, target)
    return target


def _atomic_write_json(path: Path, data: dict) -> None:
    """Reuse the registry writer so permissions and LF newlines stay consistent."""
    claude_registry._write_cfg(path, data)


def _write_json_host(path: Path, name: str, entry: dict) -> None:
    data = json.loads(diagnostics._read_bytes(path).decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise RepairError("invalid_config")
    servers = data.get("mcpServers")
    if servers is None:
        servers = data["mcpServers"] = {}
    if not isinstance(servers, dict):
        raise RepairError("invalid_config")
    servers[name] = entry
    _atomic_write_json(path, data)


def _entry_equal(left: dict, right: dict) -> bool:
    for key in COMPARE_KEYS:
        if left.get(key) != right.get(key):
            return False
    return True


def _codex_cli() -> str | None:
    """Find the official Codex CLI without changing its PATH contract."""
    configured = os.environ.get("ICODE_CODEX_BIN")
    if configured and Path(configured).is_file():
        return configured
    found = shutil.which("codex")
    if found:
        return found
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", "")) / "OpenAI" / "Codex" / "bin"
        candidates = sorted(base.glob("*/codex.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def _codex_run(args: list[str]) -> subprocess.CompletedProcess:
    """Run the official CLI; its output may carry env values and is discarded."""
    kwargs = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
    return subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kwargs)


def _codex_transport(cli: str, name: str) -> dict | None:
    result = _codex_run([cli, "mcp", "get", name, "--json"])
    if result.returncode != 0:
        return None
    try:
        payload = json.loads(result.stdout)
    except (ValueError, TypeError):
        return None
    transport = payload.get("transport") if isinstance(payload, dict) else None
    return transport if isinstance(transport, dict) else None


def _write_codex(name: str, entry: dict) -> None:
    cli = _codex_cli()
    if not cli:
        raise RepairError("codex_cli_unavailable")
    _codex_run([cli, "mcp", "remove", name])
    command = [cli, "mcp", "add", name]
    for key, value in (entry.get("env") or {}).items():
        command += ["--env", f"{key}={value}"]
    command += ["--", entry["command"]] + (entry.get("args") or [])
    _codex_run(command)
    actual = _codex_transport(cli, name)
    if actual is None or not _entry_equal(actual, entry):
        raise RepairError("codex_verify_failed")


def _probe_entry(entry: dict, timeout: float = 12.0) -> str:
    """Spawn a repaired entry and complete the MCP initialize handshake.

    Only a classification code is returned. Stderr and response content are
    discarded because both can carry user or credential material.
    """
    command = entry.get("command")
    if not isinstance(command, str) or not command:
        return "invalid_entry"
    command = [command, *[str(value) for value in entry.get("args") or []]]
    env = dict(os.environ)
    for key, value in (entry.get("env") or {}).items():
        env[str(key)] = str(value)
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            errors="replace", cwd=entry.get("cwd"), env=env, **kwargs)
    except (OSError, ValueError):
        return "spawn_failed"
    if process.stdin is None or process.stdout is None:
        process.kill()
        return "spawn_failed"
    request = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "icode-doctor", "version": "1"}},
    }) + "\n"
    lines: queue.Queue[str] = queue.Queue()

    def read_line() -> None:
        try:
            lines.put(process.stdout.readline())
        except (OSError, ValueError):
            lines.put("")

    try:
        process.stdin.write(request)
        process.stdin.flush()
        threading.Thread(target=read_line, daemon=True).start()
        try:
            line = lines.get(timeout=timeout)
        except queue.Empty:
            return "timeout"
        try:
            payload = json.loads(line)
        except (ValueError, TypeError):
            return "invalid_response"
        if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
            return "invalid_response"
        return "ok"
    except (OSError, ValueError):
        return "spawn_failed"
    finally:
        process.kill()
        try:
            process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass


def plan_repairs(config, entries_dir, *, names=None, node=None, npx=None, system=None) -> dict:
    """Classify every managed server for one host without writing anything."""
    config = Path(config).expanduser().absolute()
    entries_dir = Path(entries_dir).expanduser().absolute()
    report = {"host": str(config), "read_only": True, "rows": [],
              "summary": {"repair": 0, "repaired": 0, "unchanged": 0,
                          "skipped": 0, "failed": 0, "probed": 0}}
    try:
        live = _read_host(config)
        exports = _read_exports(entries_dir)
        resolved_node, resolved_npx = resolve_node(node, npx)
    except RepairError as exc:
        report["status"] = exc.code
        return report
    except (OSError, ValueError, UnicodeError):
        report["status"] = "invalid_config"
        return report

    requested = list(names or [])
    unknown = sorted(set(requested) - set(exports))
    for name in unknown:
        report["rows"].append({"name": name, "action": "skipped", "reason": "unmanaged"})
        report["summary"]["skipped"] += 1

    for name in sorted(exports):
        if names and name not in names:
            continue
        if not SERVER_NAME.fullmatch(name):
            report["rows"].append({"name": "<invalid-name>", "action": "skipped", "reason": "invalid_name"})
            report["summary"]["skipped"] += 1
            continue
        row = {"name": name, "action": "skipped", "before": "missing", "reason": None}
        if name not in live:
            row["reason"] = "not_registered"
            report["rows"].append(row)
            report["summary"]["skipped"] += 1
            continue
        try:
            expected = diagnostics._object(exports[name])
            row["before"] = diagnostics._entry_status(live[name], _windows(system))
            if row["before"] == "static_ok":
                # A working host entry is the authority. Exports are shared by
                # several hosts with different env shapes, so a healthy entry
                # must not be rewritten (or copied over the export) just to
                # match another host's shape.
                row.update(action="unchanged", after="static_ok")
                report["summary"]["unchanged"] += 1
                report["rows"].append(row)
                continue
            if row["before"] in {"disabled", "remote_unprobed"}:
                row.update(action="unchanged", after=row["before"])
                report["summary"]["unchanged"] += 1
                report["rows"].append(row)
                continue
            rewritten, changes = rewrite_entry(expected, resolved_node, resolved_npx, system=system)
        except RepairError as exc:
            # A Python/Venv entry has no Node reference to rebase. It is not a
            # failed repair; it is outside this repair's declared scope.
            if exc.code == "no_node_reference":
                row.update(action="skipped", reason=exc.code, after=row["before"])
                report["rows"].append(row)
                report["summary"]["skipped"] += 1
                continue
            row.update(action="failed", reason=exc.code, after=row["before"])
            report["rows"].append(row)
            report["summary"]["failed"] += 1
            continue
        except (OSError, ValueError, UnicodeError):
            row.update(action="failed", reason="export_unreadable", after=row["before"])
            report["rows"].append(row)
            report["summary"]["failed"] += 1
            continue
        row["after"] = diagnostics._entry_status(rewritten, _windows(system))
        row["changed_fields"] = changes
        if _entry_equal(live[name], rewritten):
            row["action"] = "unchanged"
            report["summary"]["unchanged"] += 1
        else:
            row["action"] = "repair"
            report["summary"]["repair"] += 1
        report["rows"].append(row)
    return report


def apply_repairs(config, entries_dir, *, names=None, node=None, npx=None, system=None,
                  probe=False) -> dict:
    """Apply the plan for one host, then re-read before reporting success."""
    config = Path(config).expanduser().absolute()
    entries_dir = Path(entries_dir).expanduser().absolute()
    current = plan_repairs(config, entries_dir, names=names, node=node, npx=npx, system=system)
    current["read_only"] = False
    if current.get("status"):
        return current
    try:
        resolved_node, resolved_npx = resolve_node(node, npx)
        exports = _read_exports(entries_dir)
        is_toml = config.suffix.lower() == ".toml"
    except RepairError as exc:
        current["status"] = exc.code
        return current
    except (OSError, ValueError, UnicodeError):
        current["status"] = "invalid_config"
        return current

    backed_up = False
    for row in current["rows"]:
        if row["action"] != "repair":
            continue
        name = row["name"]
        try:
            expected = diagnostics._object(exports[name])
            rewritten, _ = rewrite_entry(expected, resolved_node, resolved_npx, system=system)
            if not backed_up:
                # Codex is edited by its CLI; still keep the pre-change TOML.
                _backup(config)
                backed_up = True
            if is_toml:
                _write_codex(name, rewritten)
            else:
                _write_json_host(config, name, rewritten)
            claude_registry.export_entry(name, rewritten, directory=entries_dir)
            after = _read_host(config).get(name)
            if after is None or not _entry_equal(after, rewritten):
                raise RepairError("verify_failed")
            row["action"] = "repaired"
            current["summary"]["repair"] -= 1
            current["summary"]["repaired"] += 1
            if probe:
                row["probe"] = _probe_entry(rewritten)
        except RepairError as exc:
            row.update(action="failed", reason=exc.code)
            current["summary"]["repair"] -= 1
            current["summary"]["failed"] += 1
        except (OSError, ValueError, UnicodeError):
            row.update(action="failed", reason="write_failed")
            current["summary"]["repair"] -= 1
            current["summary"]["failed"] += 1
    if probe and names:
        # Explicitly selected servers can be verified without forcing a write:
        # --fix --only <name> --probe probes the current live entry.
        live = _read_host(config)
        seen = {row["name"] for row in current["rows"] if row.get("probe")}
        for name in names:
            entry = live.get(name)
            if name in seen or not isinstance(entry, dict):
                continue
            current["rows"].append({
                "name": name, "action": "probed",
                "before": diagnostics._entry_status(entry, _windows(system)),
                "probe": _probe_entry(entry),
            })
            current["summary"]["probed"] += 1
    return current


HOSTS = {
    "claude": lambda: Path.home() / ".claude.json",
    "codex": lambda: Path.home() / ".codex" / "config.toml",
    "codebuddy": lambda: Path.home() / ".codebuddy" / "mcp.json",
    "workbuddy": lambda: Path.home() / ".workbuddy" / "mcp.json",
}


def default_configs():
    configs = [HOSTS["claude"]()]
    for name in ("codebuddy", "workbuddy", "codex"):
        path = HOSTS[name]()
        if path.is_file():
            configs.append(path)
    return configs


def build_report(configs, entries_dir, *, source=None, installed=(), ticket_dir=None):
    registrations = [diagnose_registration(path, entries_dir) for path in configs]
    installations = [compare_installation(source, path) for path in installed] if source else []
    gates = summarize_gates(ticket_dir) if ticket_dir is not None else None
    problems = sum(row["summary"]["problems"] for row in registrations)
    problems += sum(row["status"] != "match" for row in installations)
    problems += bool(gates and gates["status"] in {"attention", "partial"})
    return {"schema_version": 1, "read_only": True, "network": False,
            "host": {"os": platform.system(), "arch": platform.machine()},
            "runtime": runtime_inventory(),
            "registrations": registrations, "installations": installations, "gates": gates,
            "session": {"status": "unverified", "reason": "requires_actual_host_tool_call"},
            "summary": {"problems": problems}}


def _apply_repairs(configs, entries_dir, *, only, node, npx, probe):
    hosts = []
    totals = {"repair": 0, "repaired": 0, "unchanged": 0, "skipped": 0,
              "failed": 0, "probed": 0}
    for config in configs:
        result = apply_repairs(config, entries_dir, names=only, node=node, npx=npx, probe=probe)
        hosts.append(result)
        for key in totals:
            totals[key] += result.get("summary", {}).get(key, 0)
    return {"read_only": False, "hosts": hosts, "summary": totals}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, action="append", help="JSON mcpServers or Codex TOML config; repeat for explicit hosts")
    parser.add_argument("--entries-dir", type=Path, default=Path.home() / ".claude/icode_data/mcp_entries")
    parser.add_argument("--source", type=Path, help="Verified source root for core file comparisons")
    parser.add_argument("--installed", type=Path, action="append", help="Installed root; repeat as needed")
    parser.add_argument("--ticket-dir", type=Path, help="Explicit ticket; read gate observations only")
    parser.add_argument("--host", action="append", choices=sorted(HOSTS), help="Explicit host; repeat as needed")
    parser.add_argument("--fix", action="store_true", help="Repair ICODE-managed entries from their exports")
    parser.add_argument("--only", action="append", default=[], help="Limit --fix to a server name; repeat as needed")
    parser.add_argument("--node", help="Explicit Node executable for --fix (default: host resolution)")
    parser.add_argument("--npx", help="Explicit npm npx-cli.js for --fix")
    parser.add_argument("--probe", action="store_true", help="With --fix: verify each repaired entry by MCP initialize")
    parser.add_argument("--json", action="store_true", help="Machine output (also the default)")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on observed problems; default query exits 0")
    args = parser.parse_args(argv)
    if args.installed and not args.source:
        parser.error("--installed requires --source")
    if args.probe and not args.fix:
        parser.error("--probe requires --fix")
    if (args.only or args.node or args.npx) and not args.fix:
        parser.error("--only/--node/--npx require --fix")
    if args.host and args.config:
        parser.error("--host and --config are mutually exclusive")
    configs = args.config
    if configs is None:
        configs = [HOSTS[name]() for name in args.host] if args.host else default_configs()
    installed = args.installed
    if installed is None:
        installed = [root / "skills/icode" for root in (Path.home() / ".claude", Path.home() / ".agents", Path.home() / ".workbuddy") if (root / "skills/icode").is_dir()]

    repairs = None
    if args.fix:
        repairs = _apply_repairs(
            configs, args.entries_dir, only=args.only, node=args.node,
            npx=args.npx, probe=args.probe)

    report = build_report(configs, args.entries_dir, source=args.source, installed=installed, ticket_dir=args.ticket_dir)
    if repairs is not None:
        report["read_only"] = False
        report["repairs"] = repairs
        report["summary"]["repairs"] = repairs["summary"]
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if repairs is not None:
        return 1 if repairs["summary"]["failed"] or (args.strict and report["summary"]["problems"]) else 0
    return 1 if args.strict and report["summary"]["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
