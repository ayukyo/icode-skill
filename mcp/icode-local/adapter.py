"""Select and prepare the icode-local transport adapter.

The adapter is a transport choice, not a second implementation:

* ``fastmcp``  - native FastMCP server; requires a usable loopback.
* ``node``     - Node MCP proxy + the existing synchronous Python worker.
* ``cli``      - no MCP registration; callers use ``cli.py`` directly.

This module is deliberately read-only for ``select``.  ``write-schema`` and
``prepare-node`` are explicit install steps; they never register a server.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

LOCAL = Path(__file__).resolve().parent
LIB_DIR = LOCAL.parent / "_lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

from environment_diagnostics import probe_loopback  # noqa: E402
from find_node import find_node_npx  # noqa: E402

CONTRACT_VERSION = 1
ADAPTERS = ("auto", "fastmcp", "node", "cli")
MIN_NODE_MAJOR = 18


class AdapterError(RuntimeError):
    """A deterministic adapter selection or preparation failure."""


def _windows(windows: bool | None = None) -> bool:
    return os.name == "nt" if windows is None else windows


def npm_command(node: str | None, windows: bool | None = None) -> list[str] | None:
    """Return a command prefix that runs npm, preferring node + npm-cli.js.

    Windows ``npm.cmd`` is a batch file, so invoking it directly through
    ``CreateProcess`` is unreliable.  ``node npm-cli.js`` is the portable form
    whenever the npm payload is shipped with Node.
    """
    if not node:
        return None
    node_dir = Path(node).resolve().parent
    for candidate in (
        node_dir / "node_modules" / "npm" / "bin" / "npm-cli.js",
        node_dir.parent / "lib" / "node_modules" / "npm" / "bin" / "npm-cli.js",
    ):
        if candidate.is_file():
            return [str(Path(node).resolve()), str(candidate)]
    if _windows(windows):
        cmd = node_dir / "npm.cmd"
        if cmd.is_file():
            return [os.environ.get("COMSPEC") or "cmd.exe", "/c", str(cmd)]
    else:
        npm = node_dir / "npm"
        if npm.is_file():
            return [str(npm)]
    found = shutil.which("npm")
    if not found:
        return None
    if _windows(windows) and found.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC") or "cmd.exe", "/c", found]
    return [found]


def node_major(node: str | None, timeout: float = 5.0) -> int | None:
    """Return the Node major version, or None when it cannot be observed."""
    if not node:
        return None
    try:
        result = subprocess.run(
            [node, "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (result.stdout or "").strip()
    if not text.startswith("v"):
        return None
    try:
        return int(text[1:].split(".", 1)[0])
    except ValueError:
        return None


def detect_node(windows: bool | None = None) -> dict[str, Any]:
    """Observe Node/npm without writing anything."""
    node, _npx = find_node_npx()
    major = node_major(node)
    npm = npm_command(node, windows)
    return {
        "node": node,
        "node_major": major,
        "npm": npm,
        "ready": bool(node and major is not None and major >= MIN_NODE_MAJOR and npm),
    }


def select_adapter(python_ok: bool, loopback: dict[str, Any],
                   node_ready: bool, override: str = "auto") -> dict[str, Any]:
    """Pure selection matrix; callers supply observed facts for testability."""
    if override not in ADAPTERS:
        raise AdapterError(f"unknown adapter override: {override}")
    if not python_ok:
        if override in {"fastmcp", "node", "cli"}:
            raise AdapterError(f"{override} adapter requires Python")
        return {"adapter": "none", "reason": "python_missing"}
    if override != "auto":
        if override == "node" and not node_ready:
            raise AdapterError("node adapter requires Node >= 18 and npm")
        return {"adapter": override, "reason": "override"}
    if bool(loopback.get("available")):
        return {"adapter": "fastmcp", "reason": "loopback_available"}
    status = str(loopback.get("status") or "unknown")
    if node_ready:
        return {"adapter": "node", "reason": f"loopback_{status}"}
    return {"adapter": "cli", "reason": f"loopback_{status}_no_node"}


def select_environment(target: Path = LOCAL, override: str = "auto") -> dict[str, Any]:
    """Observe the current host and return the adapter decision."""
    loopback = probe_loopback(1.0)
    node = detect_node()
    decision = select_adapter(
        python_ok=Path(sys.executable).is_file(),
        loopback=loopback,
        node_ready=bool(node["ready"]),
        override=override,
    )
    decision.update({
        "contract_version": CONTRACT_VERSION,
        "target": str(Path(target).resolve()),
        "python": sys.executable,
        "node": node["node"],
        "node_major": node["node_major"],
        "npm": node["npm"],
        "loopback": loopback,
    })
    return decision


def _write_json(path: Path, value: Any) -> None:
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    os.replace(temporary, target)


def write_schema(target: Path = LOCAL, output: Path | None = None,
                 python: str | None = None) -> dict[str, Any]:
    """Generate and validate tools_schema.json from the installed CLI."""
    target = Path(target).resolve()
    cli = target / "cli.py"
    if not cli.is_file():
        raise AdapterError(f"cli.py is missing: {cli}")
    destination = Path(output).resolve() if output else target / "tools_schema.json"
    command = [python or sys.executable, str(cli), "--compact", "dump-manifest"]
    try:
        result = subprocess.run(
            command, cwd=target, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdapterError(f"dump-manifest failed: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or "").strip()[:500]
        raise AdapterError(f"dump-manifest exited {result.returncode}: {detail}")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise AdapterError(f"dump-manifest returned invalid JSON: {exc}") from exc
    if data.get("contract_version") != CONTRACT_VERSION:
        raise AdapterError(
            f"contract_version mismatch: {data.get('contract_version')} != {CONTRACT_VERSION}")
    if data.get("server") != "icode-local":
        raise AdapterError(f"unexpected server in schema: {data.get('server')}")
    _write_json(destination, data)
    return {"ok": True, "schema": str(destination),
            "tools": len(data.get("tools", []))}


def prepare_node(target: Path = LOCAL, timeout: float = 300.0) -> dict[str, Any]:
    """Install the Node proxy dependencies from the pinned lockfile."""
    target = Path(target).resolve()
    node = detect_node()
    if not node["ready"]:
        raise AdapterError("node adapter requires Node >= 18 and npm")
    package = target / "node"
    for name in ("package.json", "package-lock.json"):
        if not (package / name).is_file():
            raise AdapterError(f"node package is incomplete: {package / name}")
    command = [*node["npm"], "ci", "--omit=dev", "--no-audit", "--no-fund"]
    try:
        result = subprocess.run(
            command, cwd=package, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdapterError(f"npm ci failed: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()[-800:]
        raise AdapterError(f"npm ci exited {result.returncode}: {detail}")
    sdk = package / "node_modules" / "@modelcontextprotocol" / "sdk" / "package.json"
    if not sdk.is_file():
        raise AdapterError("npm ci did not install @modelcontextprotocol/sdk")
    return {"ok": True, "node": node["node"], "npm": node["npm"],
            "package": str(package)}


def unregister_entries(name: str, hosts: list[str]) -> dict[str, Any]:
    """Remove managed registrations for an adapter that has no MCP server."""
    import claude_registry
    from client_registry import (
        codebuddy_unregister, codex_unregister, workbuddy_unregister,
    )
    results: dict[str, str] = {}
    for raw in hosts:
        host = raw.strip()
        if not host:
            continue
        if host == "claude":
            results[host] = "removed" if claude_registry.unregister(name) else "absent"
        elif host == "codex":
            results[host] = codex_unregister(name)
        elif host == "codebuddy":
            results[host] = codebuddy_unregister(name)
        elif host == "workbuddy":
            results[host] = workbuddy_unregister(name)
        else:
            results[host] = "unknown_host"
    # A stale export would otherwise look like a managed FastMCP template.
    entry_file = getattr(claude_registry, "ENTRY_DIR", None)
    if entry_file is not None:
        try:
            (Path(entry_file) / f"{name}.json").unlink(missing_ok=True)
        except OSError:
            pass
    return {"ok": True, "name": name, "results": results}


def build_node_entry(target: Path = LOCAL, node: str | None = None,
                     python: str | None = None) -> dict[str, Any]:
    """Build the host registration entry for the Node proxy."""
    target = Path(target).resolve()
    node = node or detect_node()["node"]
    if not node:
        raise AdapterError("node is required for the node adapter")
    proxy = target / "node" / "src" / "server.mjs"
    if not proxy.is_file():
        raise AdapterError(f"node proxy is missing: {proxy}")
    schema = target / "tools_schema.json"
    if not schema.is_file():
        raise AdapterError(f"tools_schema.json is missing: {schema}; run write-schema first")
    return {
        "command": node,
        "args": [str(proxy)],
        "cwd": str(target),
        "env": {
            "ICODE_LOCAL_PYTHON": python or sys.executable,
            "ICODE_LOCAL_CONFIG": str(target / "config.json"),
            "ICODE_LOCAL_SCHEMA": str(schema),
            "ICODE_LOCAL_WORKER_TIMEOUT_SECONDS": "300",
        },
    }


def _configure_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(encoding="utf-8", newline="\n")
        except (OSError, ValueError):
            pass


def _emit(value: Any) -> None:
    _configure_stdout()
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    sys.stdout.flush()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="adapter.py",
        description="Select and prepare the icode-local transport adapter.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    select = sub.add_parser("select", help="observe the host and choose an adapter")
    select.add_argument("--target", type=Path, default=LOCAL)
    select.add_argument("--override", choices=ADAPTERS, default="auto")
    select.add_argument("--format", choices=("json", "value"), default="json")
    schema = sub.add_parser("write-schema", help="generate tools_schema.json")
    schema.add_argument("--target", type=Path, default=LOCAL)
    schema.add_argument("--output", type=Path)
    prepare = sub.add_parser("prepare-node", help="run npm ci for the Node proxy")
    prepare.add_argument("--target", type=Path, default=LOCAL)
    prepare.add_argument("--timeout", type=float, default=300.0)
    entry = sub.add_parser("entry", help="print the Node proxy registration entry")
    entry.add_argument("--target", type=Path, default=LOCAL)
    entry.add_argument("--node")
    entry.add_argument("--python")
    entry.add_argument("--output", type=Path)
    unregister = sub.add_parser("unregister", help="remove managed MCP registrations")
    unregister.add_argument("--name", default="icode-local")
    unregister.add_argument("--hosts", default="claude",
                           help="comma-separated claude,codex,codebuddy,workbuddy")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "select":
            decision = select_environment(args.target, args.override)
            if args.format == "value":
                _configure_stdout()
                sys.stdout.write(decision["adapter"] + "\n")
                sys.stdout.flush()
            else:
                _emit(decision)
            return 0
        if args.command == "write-schema":
            _emit(write_schema(args.target, args.output))
            return 0
        if args.command == "prepare-node":
            _emit(prepare_node(args.target, args.timeout))
            return 0
        if args.command == "entry":
            entry = build_node_entry(args.target, args.node, args.python)
            if args.output is not None:
                _write_json(args.output, entry)
            _emit(entry)
            return 0
        if args.command == "unregister":
            hosts = [item for item in args.hosts.split(",") if item.strip()]
            _emit(unregister_entries(args.name, hosts))
            return 0
        raise AdapterError(f"unknown command: {args.command}")
    except AdapterError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
