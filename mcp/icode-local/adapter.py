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
import subprocess
import sys
from pathlib import Path
from typing import Any

LOCAL = Path(__file__).resolve().parent
LIB_DIR = LOCAL.parent / "_lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import transport_adapter  # noqa: E402
from transport_adapter import (  # noqa: E402
    ADAPTERS, CONTRACT_VERSION, AdapterError,
    detect_node, npm_command, node_major, select_adapter, select_environment,
)


NODE_PROXY = LIB_DIR / "node-proxy"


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


def prepare_node(target: Path = LOCAL, timeout: float = 300.0,
                 proxy: Path | None = None) -> dict[str, Any]:
    """Install the shared Node proxy dependencies from the pinned lockfile."""
    return transport_adapter.prepare_node(proxy or NODE_PROXY, timeout)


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
                     python: str | None = None,
                     proxy_dir: Path | None = None) -> dict[str, Any]:
    """Build the host registration entry for the shared Node proxy."""
    target = Path(target).resolve()
    node = node or detect_node()["node"]
    if not node:
        raise AdapterError("node is required for the node adapter")
    proxy = Path(proxy_dir).resolve() if proxy_dir else NODE_PROXY
    entry = proxy / "src" / "server.mjs"
    if not entry.is_file():
        raise AdapterError(f"node proxy is missing: {entry}")
    schema = target / "tools_schema.json"
    if not schema.is_file():
        raise AdapterError(f"tools_schema.json is missing: {schema}; run write-schema first")
    return {
        "command": node,
        "args": [str(entry)],
        "cwd": str(target),
        "env": {
            "ICODE_LOCAL_PYTHON": python or sys.executable,
            "ICODE_LOCAL_CONFIG": str(target / "config.json"),
            "ICODE_LOCAL_SCHEMA": str(schema),
            "ICODE_LOCAL_WORKER_TIMEOUT_SECONDS": "300",
            "ICODE_LOCAL_TARGET": str(target),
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
    entry.add_argument("--proxy", type=Path)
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
            entry = build_node_entry(args.target, args.node, args.python, args.proxy)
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
