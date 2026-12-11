"""Bounded, offline observations; never spawn or repair a registered command.

Only classifications and field names leave this module. Config values, arguments,
environment values and parse exception text can contain credentials.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import sys
import threading

try:
    import tomllib
except ImportError:  # Python 3.10: optional parser, never guess TOML with regex.
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

MAX_BYTES = 4 * 1024 * 1024
SERVER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
COMPARE_KEYS = ("command", "args", "env", "cwd")
LOOPBACK_BLOCKED_CODE = "ICODE_MCP_LOOPBACK_BLOCKED"


def probe_loopback(timeout: float = 1.0, windows: bool | None = None) -> dict:
    """Observe whether asyncio can create its event-loop self-pipe.

    Windows builds that pipe with ``socket.socketpair()``, which is a loopback
    TCP connection. Some VPN, TUN-proxy or endpoint-security filters break
    ``127.0.0.1``/``::1`` while normal network access keeps working; in that
    state every FastMCP server blocks before it can answer ``initialize``.
    The probe runs in a daemon thread because a blocked loopback makes
    ``socketpair()`` hang instead of raising.
    """
    windows = os.name == "nt" if windows is None else windows
    if not windows:
        return {"available": True, "status": "not_required"}

    outcome: dict[str, object] = {}

    def worker() -> None:
        try:
            left, right = socket.socketpair()
        except Exception as exc:  # A broken filter may raise, hang, or return junk.
            outcome["error"] = type(exc).__name__
            return
        left.close()
        right.close()
        outcome["ok"] = True

    thread = threading.Thread(target=worker, daemon=True, name="icode-loopback-probe")
    thread.start()
    thread.join(timeout)
    if outcome.get("ok"):
        return {"available": True, "status": "observed"}
    return {"available": False, "status": "blocked",
            "error": str(outcome.get("error") or "timeout")}


def ensure_event_loop_support(timeout: float = 2.0, windows: bool | None = None) -> None:
    """Exit with a named diagnostic when asyncio cannot create its self-pipe."""
    status = probe_loopback(timeout, windows)
    if status["status"] != "blocked":
        return
    sys.stderr.write(
        f"{LOOPBACK_BLOCKED_CODE}: loopback is unavailable ({status.get('error')}); "
        "asyncio cannot create its event-loop self-pipe. Check VPN/TUN proxy or "
        "endpoint security filtering 127.0.0.1/::1, then restart the MCP host.\n")
    sys.stderr.flush()
    raise SystemExit(78)


# A portable early warning, not a replacement for the full distribution checker.
CORE_RESOURCES = (
    "SKILL.md", "mcp/_lib/platform_entry.py", "mcp/_lib/claude_registry.py",
    "mcp/_lib/client_registry.py", "mcp/_lib/environment_diagnostics.py",
    "mcp/icode-mcp-health/server.py", "mcp/icode-mcp-health/tools_manifest.json",
    "mcp/icode-mcp-policy/policy.json", "tools/mcp_doctor.py",
    "tools/icode_delivery.py", "steps/status.md", "steps/verify.md",
    "steps/install.md", "steps/06_audit.md", "scripts/sync-to-global.sh",
)


def _remote_path(value, windows):
    return windows and value.lstrip('"').startswith(("\\\\", "//"))


def _search_command(command, search_path, windows, resolve_path=None):
    directories = search_path.split(";" if windows else os.pathsep)
    # Python's Windows which may also search cwd before the supplied PATH.
    checks = ([str(Path.cwd())] if windows else []) + directories
    for directory in checks:
        if _remote_path(directory, windows):
            return None, "network_path_uninspected"
        if resolve_path is not None:
            try:
                resolve_path(Path(directory or os.curdir).expanduser().absolute())
            except (OSError, ValueError):
                return None, "launch_path_uninspected"
    located = shutil.which(command, path=search_path)
    return located, "observed"


def runtime_inventory():
    """Observe this CLI's PATH without traversing a remote search directory."""
    rows = {}
    for name in ("python", "py", "git", "rg", "node", "wsl"):
        located, state = _search_command(name, os.environ.get("PATH", ""), os.name == "nt")
        rows[name] = {"available": bool(located) if state == "observed" else None, "status": state}
    rows["loopback"] = probe_loopback(timeout=1.0)
    return rows


def _read_bytes(path, resolve_path=None):
    path = Path(path).expanduser().absolute()
    if _remote_path(str(path), os.name == "nt"):
        raise ValueError("network_input_uninspected")
    if resolve_path is not None:
        path = resolve_path(path)
    # Refuse links and special files before opening. No runtime/config recursion.
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("linked_input")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("non_regular_input")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("input_limit")
    return raw


def _object(path, resolve_path=None):
    value = json.loads(_read_bytes(path, resolve_path).decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("object_required")
    return value


def _foreign(value, windows):
    if windows:
        return value.startswith("/") and not value.startswith("//") and "/" in value[1:]
    return bool(re.match(r"^[A-Za-z]:[\\/]", value)) or value.startswith("\\\\")


def _entry_status(entry, windows, resolve_path=None):
    if not isinstance(entry, dict):
        return "invalid_entry"
    if entry.get("disabled") is True or entry.get("enabled") is False:
        return "disabled"
    command = entry.get("command")
    if not command and isinstance(entry.get("url"), str) and entry["url"]:
        return "remote_unprobed"
    args, env, cwd = entry.get("args", []), entry.get("env", {}), entry.get("cwd")
    if (not isinstance(command, str) or not command.strip()
            or not isinstance(args, list) or not all(isinstance(a, str) for a in args)
            or not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())
            or (cwd is not None and not isinstance(cwd, str))):
        return "invalid_entry"
    if any("\x00" in value for value in [command, *args, *([cwd] if cwd else [])]):
        return "invalid_entry"
    if any(_foreign(value, windows) for value in [command, *args, *([cwd] if cwd else [])]):
        return "foreign_os"
    # Do not access UNC/device targets in an offline diagnostic.
    if any(_remote_path(value, windows) for value in [command, *args, *([cwd] if cwd else [])]):
        return "network_path_uninspected"
    launch_env = {k.upper(): v for k, v in env.items()} if windows else env
    search_path = launch_env.get("PATH", os.environ.get("PATH", ""))
    if cwd:
        try:
            directory = Path(cwd).expanduser().absolute()
            if resolve_path is not None:
                directory = resolve_path(directory)
        except (OSError, ValueError):
            return "launch_path_uninspected"
        if not directory.is_dir():
            return "cwd_not_found"
    if "/" in command or "\\" in command or re.match(r"^[A-Za-z]:", command):
        path = Path(command).expanduser()
        if not path.is_absolute():
            # Relative command paths depend on the host's launch directory.
            if not cwd:
                return "relative_command_unresolved"
            path = Path(cwd) / path
    else:
        located, state = _search_command(command, search_path, windows, resolve_path)
        if state != "observed":
            return state
        if not located:
            return "command_not_found"
        path = Path(located)
    try:
        path = path.absolute()
        if resolve_path is not None:
            path = resolve_path(path)
    except (OSError, ValueError):
        return "launch_path_uninspected"
    if not path.is_file():
        return "command_not_found"
    if windows:
        try:
            with path.open("rb") as stream:
                if stream.read(128).startswith(b"#!"):
                    return "wrapper_shebang"
        except OSError:
            return "command_unreadable"
    if not windows and not os.access(path, os.X_OK):
        return "command_not_executable"
    for argument in args:
        # Only explicit local runner files; package names, switches, URLs and
        # filesystem-server allowed roots are not launch entrypoints.
        candidate = Path(argument)
        if candidate.is_absolute() and candidate.suffix.lower() in {".py", ".js", ".mjs", ".cjs", ".cmd", ".exe"}:
            try:
                if resolve_path is not None:
                    candidate = resolve_path(candidate)
            except (OSError, ValueError):
                return "launch_path_uninspected"
            if not candidate.is_file():
                return "stale_entrypoint"
    # An absolute Node executable only starts npx itself. Its package launcher
    # still resolves the child `node` through PATH on Windows.
    if (windows and path.name.lower() in {"node", "node.exe"} and args
            and Path(args[0]).name.lower() == "npx-cli.js"):
        located, state = _search_command("node", search_path, windows, resolve_path)
        if state != "observed":
            return state
        if not located:
            return "node_runner_not_found"
    return "static_ok"


def _entry_adapter(entry):
    """Return the transport adapter recorded in, or inferable from, an entry."""
    if not isinstance(entry, dict):
        return None
    meta = entry.get("_meta")
    if isinstance(meta, dict) and isinstance(meta.get("adapter"), str):
        return meta["adapter"]
    args = entry.get("args") or []
    if any(str(item).lower().endswith("server.mjs") for item in args):
        return "node"
    if any(str(item).lower().endswith("server.py") for item in args):
        return "fastmcp"
    return None


def diagnose_registration(host_config, entries_dir=None, *, system=None, max_servers=100, resolve_path=None):
    """Read JSON mcpServers or Codex TOML mcp_servers under one path policy.

    static_ok only covers the launch command and platform shape. It does not
    certify packages, remote services, a handshake or the current session.
    """
    report = {"schema_version": 1, "read_only": True, "status": "observed",
              "config": str(host_config), "servers": [],
              "session": {"status": "unverified", "reason": "static_check_only"},
              "summary": {"total": 0, "problems": 0}}
    try:
        raw = _read_bytes(host_config, resolve_path).decode("utf-8-sig")
        is_toml = Path(host_config).suffix.lower() == ".toml"
        if is_toml and tomllib is None:
            report.update(status="toml_parser_unavailable", summary={"total": 0, "problems": 1})
            return report
        config = tomllib.loads(raw) if is_toml else json.loads(raw)
        if not isinstance(config, dict):
            raise ValueError("object_required")
        servers = config.get("mcp_servers" if is_toml else "mcpServers", {})
        if not isinstance(servers, dict):
            raise ValueError("servers_object_required")
    except (OSError, ValueError, UnicodeError):
        report.update(status="invalid_config", summary={"total": 0, "problems": 1})
        return report
    exports = {}
    try:
        if entries_dir is not None:
            directory = Path(entries_dir).expanduser().absolute()
            if _remote_path(str(entries_dir), (system or os.name).lower() in {"windows", "win32", "nt"}):
                report.update(status="entries_unreadable", summary={"total": 0, "problems": 1})
                return report
            if resolve_path is not None:
                directory = resolve_path(directory)
            if directory.exists():
                if directory.is_symlink() or not directory.is_dir():
                    raise ValueError("invalid_entries_directory")
                # Bound enumeration too, before opening any exported entry.
                for path in directory.glob("*.json"):
                    exports[path.stem] = path
                    if len(exports) > max_servers:
                        raise ValueError("inventory_limit")
        names = sorted(set(servers) | set(exports))
        if len(names) > max_servers:
            raise ValueError("inventory_limit")
    except (OSError, ValueError):
        report.update(status="limit_exceeded", summary={"total": 0, "problems": 1})
        return report
    windows = (system or os.name).lower() in {"windows", "win32", "nt"}
    for name in names:
        row = {"name": name if SERVER_NAME.fullmatch(name) else "<invalid-name>",
               "status": "missing", "drift": False, "different_fields": [], "expected_status": "absent",
               "adapter": _entry_adapter(servers.get(name)) or _entry_adapter(exports.get(name))}
        if not SERVER_NAME.fullmatch(name):
            row["status"] = "invalid_name"
        else:
            if name in servers:
                row["status"] = _entry_status(servers[name], windows, resolve_path)
            if name in exports:
                try:
                    expected = _object(exports[name], resolve_path)
                    row["expected_status"] = _entry_status(expected, windows, resolve_path)
                    actual = servers.get(name)
                    if isinstance(actual, dict):
                        # These adapters intentionally publish command/args/env only.
                        # An explicitly configured cwd must still be checked.
                        omitted_cwd = actual.get("cwd") is None and (
                            is_toml or Path(host_config).parent.name in {".codebuddy", ".workbuddy"})
                        row["different_fields"] = [k for k in COMPARE_KEYS
                            if not (k == "cwd" and omitted_cwd) and actual.get(k) != expected.get(k)]
                        row["drift"] = bool(row["different_fields"])
                except (OSError, ValueError, UnicodeError):
                    row["expected_status"] = "unreadable"
        report["servers"].append(row)
    neutral = {"static_ok", "disabled", "remote_unprobed"}
    # Drift stays visible per row. Several hosts share one export with
    # different env shapes, so a healthy entry must not become a "problem"
    # just because another host customized PATH. A non-neutral status is
    # already counted above.
    report["summary"] = {"total": len(names), "problems": sum(
        row["status"] not in neutral or row["expected_status"] not in neutral | {"absent"}
        for row in report["servers"])}
    return report


def compare_installation(source, installed):
    """Compare only declared core files, without reading user configurations."""
    report = {"scope": "core_runtime_resources", "status": "match", "source": str(source), "installed": str(installed),
              "checked_files": 0, "changed": [], "missing": [], "unreadable": []}
    for relative in CORE_RESOURCES:
        try:
            wanted = hashlib.sha256(_read_bytes(Path(source) / relative)).hexdigest()
        except (OSError, ValueError):
            report["unreadable"].append({"path": relative, "side": "source"})
            continue
        try:
            actual = hashlib.sha256(_read_bytes(Path(installed) / relative)).hexdigest()
        except FileNotFoundError:
            report["missing"].append(relative)
            continue
        except (OSError, ValueError):
            report["unreadable"].append({"path": relative, "side": "installed"})
            continue
        report["checked_files"] += 1
        if actual != wanted:
            report["changed"].append({"path": relative, "source_sha256": wanted, "installed_sha256": actual})
    if any(report[key] for key in ("changed", "missing", "unreadable")):
        report["status"] = "drift"
    return report


def summarize_gates(out_dir):
    """Surface recorded degradation; this observation never changes a gate verdict."""
    root = Path(out_dir)
    report = {"schema_version": 1, "read_only": True, "status": "untracked",
              "thinking": {"total": 0, "success": 0, "degraded": 0, "blocked": 0},
              "mcp": {}, "errors": []}
    trace = root / ".thinking_gate_trace.jsonl"
    if trace.exists():
        report["status"] = "observed"
        try:
            raw = _read_bytes(trace).decode("utf-8-sig")
        except (OSError, ValueError, UnicodeError):
            report["errors"].append("thinking_trace_unreadable")
        else:
            rows, errors = [], set()
            for line in raw.splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    errors.add("thinking_trace_invalid_json")
                    continue
                if (not isinstance(row, dict) or not isinstance(row.get("result"), str)
                        or row["result"] not in {"pending", "success", "degraded", "blocked"}):
                    errors.add("thinking_trace_invalid_record")
                    continue
                rows.append(row)
            # Preserve all terminal history, including prior degradation. Only
            # a later terminal for this same step can resolve a pending record.
            later_terminal = set()
            for row in reversed(rows):
                step = row.get("step")
                if row["result"] == "pending":
                    if not isinstance(step, str) or not step:
                        errors.add("thinking_trace_invalid_record")
                    elif step not in later_terminal:
                        errors.add("thinking_trace_unfinished_pending")
                    continue
                if isinstance(step, str) and step:
                    later_terminal.add(step)
                report["thinking"]["total"] += 1
                report["thinking"][row["result"]] += 1
            report["errors"].extend(sorted(errors))
    mcp_report = root / ".mcp_gate_report.json"
    if mcp_report.exists():
        if report["status"] == "untracked":
            report["status"] = "observed"
        try:
            data = _object(mcp_report)
            for key in ("unavailable_before_call", "degraded_after_attempt", "missing_gate", "schema_errors"):
                value = data.get(key, 0)
                if type(value) is not int or value < 0:
                    raise ValueError("invalid_counter")
                report["mcp"][key] = value
        except (OSError, ValueError, UnicodeError):
            report["errors"].append("mcp_report_unreadable")
    if report["thinking"]["degraded"] or report["thinking"]["blocked"] or any(report["mcp"].values()):
        report["status"] = "attention"
    if report["errors"]:
        report["status"] = "partial"
    if report["status"] in {"attention", "partial"}:
        report["next_action"] = "Run tools/mcp_doctor.py --json; inspect the original gate trace locally; reload the host session after authorized repair."
    return report
