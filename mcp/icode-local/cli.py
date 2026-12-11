"""Synchronous CLI and line worker for icode-local.

The MCP server uses FastMCP, whose asyncio event loop builds a Windows
self-pipe with ``socket.socketpair()``.  Hosts that block loopback therefore
hang before ``initialize`` even though the tool functions themselves are
synchronous.  This entry point calls the same functions without creating an
event loop, so it remains usable as a declared degradation path.

The ``worker`` command is an internal adapter protocol: one JSON request per
line on stdin, one JSON response per line on stdout.  It is intentionally
small so a future Node MCP proxy can reuse it instead of duplicating business
logic.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import inspect
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, TextIO

LOCAL = Path(__file__).resolve().parent
SERVER_PATH = LOCAL / "server.py"
MANIFEST_PATH = LOCAL / "tools_manifest.json"
CONTRACT_VERSION = 1


class CliError(Exception):
    """A deterministic CLI failure with a stable error code and exit status."""

    def __init__(self, code: str, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


def _configure_stdio() -> None:
    """Keep JSON UTF-8 and LF on Windows pipes and consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", newline="\n")
            except (OSError, ValueError):
                pass
    reconfigure = getattr(sys.stdin, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


def _load_server(path: Path = SERVER_PATH) -> ModuleType:
    """Import server.py without running its ``__main__`` MCP entry point."""
    spec = importlib.util.spec_from_file_location("_icode_local_cli_server", path)
    if spec is None or spec.loader is None:
        raise CliError("server_unavailable", f"cannot load {path}", 1)
    module = importlib.util.module_from_spec(spec)
    try:
        # Import-time output must not corrupt a worker's JSON stdout.
        with contextlib.redirect_stdout(sys.stderr):
            spec.loader.exec_module(module)
    except Exception as exc:
        raise CliError(
            "server_unavailable",
            f"cannot import {path}: {type(exc).__name__}: {exc}",
            1,
        ) from exc
    return module


def _tools(server: ModuleType) -> list[Any]:
    manager = getattr(getattr(server, "mcp", None), "_tool_manager", None)
    if manager is None:
        raise CliError("server_unavailable", "server does not expose a tool manager", 1)
    return list(manager.list_tools())


def _manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CliError("manifest_unavailable", f"cannot read {path}: {exc}", 1) from exc
    if not isinstance(data, dict) or not isinstance(data.get("tools"), list):
        raise CliError("manifest_invalid", f"{path} does not contain a tools list", 1)
    return data


def _policy_rows(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for row in data["tools"]:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            raise CliError("manifest_invalid", "manifest tool rows must be objects with a name", 1)
        name = row["name"]
        if name in rows:
            raise CliError("manifest_invalid", f"duplicate tool: {name}", 1)
        for key in ("read_only", "deterministic", "network"):
            if not isinstance(row.get(key), bool):
                raise CliError("manifest_invalid", f"{name}.{key} must be a boolean", 1)
        rows[name] = row
    return rows


def _check_contract(tools: list[Any], policy: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Fail closed when the manifest and FastMCP registrations disagree."""
    by_name = {tool.name: tool for tool in tools}
    missing = set(policy) - set(by_name)
    extra = set(by_name) - set(policy)
    if missing or extra:
        raise CliError(
            "manifest_drift",
            f"manifest/tool mismatch: missing={sorted(missing)} extra={sorted(extra)}",
            1,
        )
    return by_name


def _annotations(tool: Any) -> Any:
    value = getattr(tool, "annotations", None)
    if value is None:
        return None
    dump = getattr(value, "model_dump", None)
    return dump(by_alias=True, exclude_none=True) if dump is not None else value


def _describe(tool: Any, policy: dict[str, Any], fn: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": getattr(tool, "description", None),
        "read_only": policy["read_only"],
        "deterministic": policy["deterministic"],
        "network": policy["network"],
        "async": inspect.iscoroutinefunction(fn),
        "annotations": _annotations(tool),
    }


def _schema(tool: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": getattr(tool, "description", None),
        "inputSchema": getattr(tool, "parameters", None),
        "outputSchema": getattr(tool, "output_schema", None),
        "annotations": _annotations(tool),
    }


def _function(server: ModuleType, name: str) -> Any:
    fn = getattr(server, name, None)
    if not callable(fn):
        raise CliError("unknown_tool", f"tool is not callable: {name}")
    return fn


def _bind(fn: Any, args: dict[str, Any], tool: Any) -> None:
    """Validate names/required fields; use jsonschema when it is installed."""
    try:
        inspect.signature(fn).bind(**args)
    except TypeError as exc:
        raise CliError("invalid_arguments", str(exc)) from exc
    parameters = getattr(tool, "parameters", None)
    if not parameters:
        return
    try:
        import jsonschema
    except ImportError:
        return
    try:
        jsonschema.validate(args, parameters)
    except Exception as exc:  # ValidationError or a bad generated schema
        raise CliError("invalid_arguments", str(exc)) from exc


def _invoke(server: ModuleType, tool: Any, args: dict[str, Any]) -> Any:
    fn = _function(server, tool.name)
    if inspect.iscoroutinefunction(fn):
        raise CliError(
            "requires_event_loop",
            f"{tool.name} needs an asyncio event loop; use MCP on a loopback-capable host",
            1,
        )
    _bind(fn, args, tool)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = fn(**args)
    except Exception as exc:
        raise CliError("tool_crashed", f"{type(exc).__name__}: {exc}", 1) from exc
    if inspect.isawaitable(result):
        close = getattr(result, "close", None)
        if close is not None:
            close()
        raise CliError(
            "requires_event_loop",
            f"{tool.name} returned an awaitable; use MCP on a loopback-capable host",
            1,
        )
    return result


def _error(code: str, message: str) -> dict[str, Any]:
    return {"error_code": code, "error": message, "confidence": None}


def _emit(value: Any, stream: TextIO, compact: bool) -> None:
    text = json.dumps(value, ensure_ascii=False, default=str, indent=None if compact else 2)
    stream.write(text + "\n")
    stream.flush()


def _arguments(args: argparse.Namespace) -> dict[str, Any]:
    if args.args_json is not None and args.args_file is not None:
        raise CliError("invalid_arguments", "--args-json and --args-file are mutually exclusive")
    if args.args_file is not None:
        try:
            text = (
                sys.stdin.read()
                if args.args_file == "-"
                else Path(args.args_file).read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            raise CliError("invalid_arguments", f"cannot read arguments file: {exc}") from exc
    elif args.args_json is not None:
        text = args.args_json
    else:
        return {}
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise CliError("invalid_arguments", f"arguments are not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise CliError("invalid_arguments", "arguments must be a JSON object")
    return value


def _dispatch(command: str, args: argparse.Namespace, server: ModuleType,
              data: dict[str, Any]) -> int:
    policy = _policy_rows(data)
    by_name = _check_contract(_tools(server), policy)
    if command == "list":
        rows = [
            _describe(by_name[name], policy[name], _function(server, name))
            for name in sorted(by_name)
        ]
        _emit(rows, sys.stdout, args.compact)
        return 0
    if command == "schema":
        if args.tool not in by_name:
            raise CliError("unknown_tool", f"unknown tool: {args.tool}")
        _emit(_schema(by_name[args.tool]), sys.stdout, args.compact)
        return 0
    if command == "dump-manifest":
        rows = []
        for row in data["tools"]:
            name = row["name"]
            tool = by_name[name]
            rows.append({
                "name": name,
                "description": getattr(tool, "description", None),
                "read_only": policy[name]["read_only"],
                "deterministic": policy[name]["deterministic"],
                "network": policy[name]["network"],
                "async": inspect.iscoroutinefunction(_function(server, name)),
                "inputSchema": getattr(tool, "parameters", None),
                "outputSchema": getattr(tool, "output_schema", None),
                "annotations": _annotations(tool),
            })
        _emit({
            "contract_version": CONTRACT_VERSION,
            "server": data.get("server"),
            "api_key_required": data.get("api_key_required"),
            "purpose": data.get("purpose"),
            "tools": rows,
        }, sys.stdout, args.compact)
        return 0
    if command == "call":
        if args.tool not in by_name:
            raise CliError("unknown_tool", f"unknown tool: {args.tool}")
        result = _invoke(server, by_name[args.tool], getattr(args, "parsed_args", {}))
        _emit(result, sys.stdout, args.compact)
        return 1 if isinstance(result, dict) and result.get("error_code") else 0
    raise CliError("invalid_command", f"unknown command: {command}")


def _run_worker(server: ModuleType, data: dict[str, Any], stdin: TextIO,
                stdout: TextIO) -> int:
    """Serve line-delimited JSON requests; never create an event loop."""
    by_name = _check_contract(_tools(server), _policy_rows(data))
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        request_id: Any = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise CliError("invalid_request", "request must be a JSON object")
            request_id = request.get("id")
            name = request.get("tool")
            if not isinstance(name, str):
                raise CliError("invalid_request", "request.tool must be a string")
            args = request.get("args", {})
            if args is None:
                args = {}
            if not isinstance(args, dict):
                raise CliError("invalid_arguments", "request.args must be a JSON object")
            if name not in by_name:
                raise CliError("unknown_tool", f"unknown tool: {name}")
            # ok=True means the call completed; tool-level failures stay in result.error_code.
            response = {"id": request_id, "ok": True, "result": _invoke(server, by_name[name], args)}
        except CliError as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": exc.code, "message": exc.message}}
        except ValueError as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": "invalid_request", "message": str(exc)}}
        except Exception as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": "worker_crashed",
                                  "message": f"{type(exc).__name__}: {exc}"}}
        _emit(response, stdout, compact=True)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="Synchronous icode-local access without the asyncio MCP transport.",
    )
    parser.add_argument("--config", type=Path,
                        help="set ICODE_LOCAL_CONFIG for this process (place before the command)")
    parser.add_argument("--compact", action="store_true",
                        help="emit single-line JSON (place before the command)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list tools with policy fields and async markers")
    schema = sub.add_parser("schema", help="print one tool's MCP schema")
    schema.add_argument("tool")
    call = sub.add_parser("call", help="call one tool synchronously")
    call.add_argument("tool")
    group = call.add_mutually_exclusive_group()
    group.add_argument("--args-json", help="tool arguments as a JSON object")
    group.add_argument("--args-file", help="read arguments from a JSON file, or - for stdin")
    sub.add_parser("dump-manifest", help="print the generated tool contract with schemas")
    sub.add_parser("worker", help="internal line-delimited JSON adapter protocol")
    return parser


def main(argv: list[str] | None = None, *, server: ModuleType | None = None,
         manifest_path: Path | None = None) -> int:
    _configure_stdio()
    args = _parser().parse_args(argv)
    previous = os.environ.get("ICODE_LOCAL_CONFIG")
    if args.config is not None:
        os.environ["ICODE_LOCAL_CONFIG"] = str(args.config)
    compact = True if args.command == "worker" else args.compact
    try:
        data = _manifest(manifest_path or MANIFEST_PATH)
        runtime = server or _load_server()
        if args.command == "worker":
            return _run_worker(runtime, data, sys.stdin, sys.stdout)
        if args.command == "call":
            args.parsed_args = _arguments(args)
        return _dispatch(args.command, args, runtime, data)
    except CliError as exc:
        _emit(_error(exc.code, exc.message), sys.stdout, compact)
        return exc.exit_code
    except Exception as exc:  # Last-resort boundary: never dump a raw traceback.
        _emit(_error("cli_crashed", f"{type(exc).__name__}: {exc}"), sys.stdout, compact)
        return 1
    finally:
        if args.config is not None:
            if previous is None:
                os.environ.pop("ICODE_LOCAL_CONFIG", None)
            else:
                os.environ["ICODE_LOCAL_CONFIG"] = previous


if __name__ == "__main__":
    raise SystemExit(main())
