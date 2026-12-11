"""Transport adapter selection and preparation for local Python MCP servers.

The MCP business logic stays in each server's ``server.py``.  This module only
chooses how the host reaches it:

* ``fastmcp`` - native FastMCP stdio transport; requires a usable loopback.
* ``node``    - shared Node MCP proxy + ``fastmcp_worker.py`` (no loopback).
* ``cli``     - no MCP registration (callers use a server-specific CLI).

FastMCP remains the default.  The Node proxy is selected only when the
loopback guard reports blocked/unknown and Node+npm are usable.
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

LIB = Path(__file__).resolve().parent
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
    from find_node import find_node_npx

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


def select_environment(target: Path | None = None, override: str = "auto") -> dict[str, Any]:
    """Observe the current host and return the adapter decision."""
    from environment_diagnostics import probe_loopback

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
        "target": str(Path(target).resolve()) if target is not None else None,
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


def _validate_schema(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        raise AdapterError("tools schema must be a JSON object")
    if data.get("contract_version") != CONTRACT_VERSION:
        raise AdapterError(
            f"contract_version mismatch: {data.get('contract_version')} != {CONTRACT_VERSION}")
    server = data.get("server")
    if not isinstance(server, str) or not server:
        raise AdapterError("tools schema has no server name")
    tools = data.get("tools")
    if not isinstance(tools, list):
        raise AdapterError("tools schema must contain a tools array")
    names: set[str] = set()
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"]:
            raise AdapterError("every tool must have a non-empty name")
        if tool["name"] in names:
            raise AdapterError(f"duplicate tool: {tool['name']}")
        names.add(tool["name"])
        schema = tool.get("inputSchema")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            raise AdapterError(f"{tool['name']}.inputSchema must be an object schema")
        output = tool.get("outputSchema")
        if output is not None and (
            not isinstance(output, dict) or output.get("type") != "object"
        ):
            raise AdapterError(f"{tool['name']}.outputSchema must be an object schema")
        for key in ("read_only", "deterministic", "network", "async"):
            if not isinstance(tool.get(key), bool):
                raise AdapterError(f"{tool['name']}.{key} must be a boolean")
    return tools


def write_schema(server: Path, output: Path | None = None,
                 python: str | None = None, config_env: str | None = None,
                 config: Path | None = None) -> dict[str, Any]:
    """Generate and validate tools_schema.json for a FastMCP server."""
    server = Path(server).resolve()
    if not server.is_file():
        raise AdapterError(f"server.py is missing: {server}")
    destination = Path(output).resolve() if output else server.parent / "tools_schema.json"
    worker = LIB / "fastmcp_worker.py"
    command = [python or sys.executable, str(worker), "manifest", "--server", str(server)]
    if config_env:
        command.extend(["--config-env", config_env])
    if config:
        command.extend(["--config", str(Path(config).resolve())])
    try:
        result = subprocess.run(
            command, cwd=server.parent, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdapterError(f"manifest failed: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or "").strip()[-500:]
        raise AdapterError(f"manifest exited {result.returncode}: {detail}")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise AdapterError(f"manifest returned invalid JSON: {exc}") from exc
    tools = _validate_schema(data)
    _write_json(destination, data)
    return {"ok": True, "schema": str(destination), "server": data["server"],
            "tools": len(tools)}


def prepare_node(proxy: Path | None = None, timeout: float = 300.0) -> dict[str, Any]:
    """Install the shared Node proxy dependencies from the pinned lockfile."""
    proxy = Path(proxy).resolve() if proxy else LIB / "node-proxy"
    node = detect_node()
    if not node["ready"]:
        raise AdapterError("node adapter requires Node >= 18 and npm")
    for name in ("package.json", "package-lock.json"):
        if not (proxy / name).is_file():
            raise AdapterError(f"node package is incomplete: {proxy / name}")
    command = [*node["npm"], "ci", "--omit=dev", "--no-audit", "--no-fund"]
    try:
        result = subprocess.run(
            command, cwd=proxy, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdapterError(f"npm ci failed: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()[-800:]
        raise AdapterError(f"npm ci exited {result.returncode}: {detail}")
    sdk = proxy / "node_modules" / "@modelcontextprotocol" / "sdk" / "package.json"
    if not sdk.is_file():
        raise AdapterError("npm ci did not install @modelcontextprotocol/sdk")
    return {"ok": True, "node": node["node"], "npm": node["npm"],
            "package": str(proxy)}


def build_entry(server_name: str, server: Path, config_env: str, config: Path,
                schema: Path, python: str, proxy: Path | None = None,
                node: str | None = None) -> dict[str, Any]:
    """Build the host registration entry for the shared Node proxy."""
    proxy = Path(proxy).resolve() if proxy else LIB / "node-proxy"
    node = node or detect_node()["node"]
    if not node:
        raise AdapterError("node is required for the node adapter")
    proxy_entry = proxy / "src" / "server.mjs"
    if not proxy_entry.is_file():
        raise AdapterError(f"node proxy is missing: {proxy_entry}")
    server = Path(server).resolve()
    if not server.is_file():
        raise AdapterError(f"server.py is missing: {server}")
    config = Path(config).resolve()
    schema = Path(schema).resolve()
    if not schema.is_file():
        raise AdapterError(f"tools_schema.json is missing: {schema}; run write-schema first")
    worker = LIB / "fastmcp_worker.py"
    worker_command = [
        python, str(worker), "worker", "--server", str(server),
        "--config-env", config_env, "--config", str(config),
    ]
    schema_command = [
        python, str(worker), "manifest", "--server", str(server),
        "--config-env", config_env, "--config", str(config),
    ]
    return {
        "command": node,
        "args": [str(proxy_entry)],
        "cwd": str(server.parent),
        "env": {
            config_env: str(config),
            "ICODE_LOCAL_SCHEMA": str(schema),
            "ICODE_LOCAL_SCHEMA_COMMAND": json.dumps(schema_command, ensure_ascii=False),
            "ICODE_LOCAL_WORKER_COMMAND": json.dumps(worker_command, ensure_ascii=False),
            "ICODE_LOCAL_WORKER_TIMEOUT_SECONDS": "300",
            "ICODE_LOCAL_TARGET": str(server.parent),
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
        prog="transport_adapter.py",
        description="Select and prepare the transport adapter for a local Python MCP.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    select = sub.add_parser("select", help="observe the host and choose an adapter")
    select.add_argument("--target", type=Path)
    select.add_argument("--override", choices=ADAPTERS, default="auto")
    select.add_argument("--format", choices=("json", "value"), default="json")
    schema = sub.add_parser("write-schema", help="generate tools_schema.json")
    schema.add_argument("--server", type=Path, required=True)
    schema.add_argument("--config-env")
    schema.add_argument("--config", type=Path)
    schema.add_argument("--output", type=Path)
    schema.add_argument("--python")
    prepare = sub.add_parser("prepare-node", help="run npm ci for the shared proxy")
    prepare.add_argument("--proxy", type=Path)
    prepare.add_argument("--timeout", type=float, default=300.0)
    entry = sub.add_parser("entry", help="print the Node proxy registration entry")
    entry.add_argument("--server-name", required=True)
    entry.add_argument("--server", type=Path, required=True)
    entry.add_argument("--config-env", required=True)
    entry.add_argument("--config", type=Path, required=True)
    entry.add_argument("--schema", type=Path, required=True)
    entry.add_argument("--python", required=True)
    entry.add_argument("--proxy", type=Path)
    entry.add_argument("--node")
    entry.add_argument("--output", type=Path)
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
            _emit(write_schema(args.server, args.output, args.python,
                               args.config_env, args.config))
            return 0
        if args.command == "prepare-node":
            _emit(prepare_node(args.proxy, args.timeout))
            return 0
        if args.command == "entry":
            entry = build_entry(args.server_name, args.server, args.config_env,
                                args.config, args.schema, args.python,
                                args.proxy, args.node)
            if args.output is not None:
                _write_json(args.output, entry)
            _emit(entry)
            return 0
        raise AdapterError(f"unknown command: {args.command}")
    except AdapterError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
