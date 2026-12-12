"""Schema dumper and synchronous line worker for FastMCP servers.

FastMCP's stdio transport creates an asyncio self-pipe with
``socket.socketpair()``.  Hosts that block loopback can therefore hang before
``initialize`` even though the registered tool functions are ordinary Python.
This module imports a server module and calls its registered tools directly,
without starting the FastMCP transport.

Two internal protocols are provided:

* ``manifest`` - print the installed server's MCP tool contract as JSON.
* ``worker``   - one JSON request per line on stdin, one JSON response per
  line on stdout.  ``ok=true`` means the call completed; tool-level failures
  stay in the returned ``result`` (for example ``error_code``).

Both are consumed by the shared Node proxy under ``_lib/node-proxy``.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

CONTRACT_VERSION = 1
SERVER_MODULE_NAME = "_icode_fastmcp_worker_server"


class WorkerError(RuntimeError):
    """A deterministic worker failure with a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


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


def _load_server(path: Path) -> Any:
    """Import a server module without running its ``__main__`` entry point."""
    path = Path(path).resolve()
    if not path.is_file():
        raise WorkerError("server_unavailable", f"server.py is missing: {path}")
    spec = importlib.util.spec_from_file_location(SERVER_MODULE_NAME, path)
    if spec is None or spec.loader is None:
        raise WorkerError("server_unavailable", f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[SERVER_MODULE_NAME] = module
    try:
        # Import-time output must not corrupt a worker's JSON stdout.
        with contextlib.redirect_stdout(sys.stderr):
            spec.loader.exec_module(module)
    except Exception as exc:
        raise WorkerError(
            "server_unavailable",
            f"cannot import {path}: {type(exc).__name__}: {exc}",
        ) from exc
    return module


def _manager(server: Any) -> Any:
    manager = getattr(server, "_tool_manager", None)
    if manager is None:
        raise WorkerError("server_unavailable", "server does not expose a tool manager")
    return manager


def _tools(server: Any) -> list[Any]:
    manager = _manager(server)
    tools = getattr(manager, "_tools", None)
    if not isinstance(tools, dict):
        raise WorkerError("server_unavailable", "tool manager has no tool registry")
    return sorted(tools.values(), key=lambda item: item.name)


def _policy_rows(server_path: Path) -> dict[str, dict[str, Any]]:
    """Read optional manifest policy flags without requiring a manifest."""
    manifest = Path(server_path).resolve().parent / "tools_manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = data.get("tools") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            result[row["name"]] = row
    return result


def _annotation(row: Any, name: str) -> bool:
    value = getattr(row, name, None)
    return value if isinstance(value, bool) else False


def _policy(tool: Any, manifest_rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Merge optional manifest flags over FastMCP annotations."""
    annotations = getattr(tool, "annotations", None)
    row = manifest_rows.get(tool.name, {})
    values: dict[str, Any] = {}
    for key, attribute, default in (
        ("read_only", "readOnlyHint", False),
        ("deterministic", "idempotentHint", False),
        ("network", "openWorldHint", False),
    ):
        override = row.get(key) if isinstance(row, dict) else None
        values[key] = override if isinstance(override, bool) else _annotation(annotations, attribute)
        if not isinstance(values[key], bool):
            values[key] = default
    return values


def _tool_schema(tool: Any, manifest_rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    annotations = getattr(tool, "annotations", None)
    annotated = None
    if annotations is not None and hasattr(annotations, "model_dump"):
        annotated = annotations.model_dump(exclude_none=True)
    schema: dict[str, Any] = {
        "name": tool.name,
        "description": tool.description or "",
        "inputSchema": tool.parameters,
        "outputSchema": tool.output_schema,
        "annotations": annotated,
        # The worker supplies the event loop, so every registered tool is
        # callable through this transport, including async functions.
        "async": False,
        **_policy(tool, manifest_rows),
    }
    return schema


def manifest(server_path: Path) -> dict[str, Any]:
    module = _load_server(server_path)
    server = getattr(module, "mcp", None)
    if server is None:
        raise WorkerError("server_unavailable", "server module has no mcp instance")
    rows = _policy_rows(server_path)
    tools = [_tool_schema(tool, rows) for tool in _tools(server)]
    return {
        "contract_version": CONTRACT_VERSION,
        "server": getattr(server, "name", ""),
        "tools": tools,
    }


def _write_json(path: Path, value: Any) -> None:
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    os.replace(temporary, target)


def _arguments(tool: Any, args: dict[str, Any]) -> dict[str, Any]:
    """Validate arguments with FastMCP's generated Pydantic model."""
    metadata = getattr(tool, "fn_metadata", None)
    model = getattr(metadata, "arg_model", None)
    if model is None:
        return dict(args)
    try:
        return model.model_validate(args).model_dump()
    except Exception as exc:
        raise WorkerError("invalid_arguments", str(exc)) from exc


def _invoke(tool: Any, args: dict[str, Any]) -> Any:
    """Call a registered tool without creating an asyncio event loop.

    Sync functions are called directly.  Async functions that never await
    (many "local" tools are declared async for uniformity) complete through a
    single ``send(None)``; functions that actually await need an event loop and
    return a stable ``requires_event_loop`` error instead of hanging.
    """
    if getattr(tool, "context_kwarg", None):
        raise WorkerError(
            "requires_event_loop",
            f"{tool.name} requires a FastMCP context and cannot run in the sync worker",
        )
    kwargs = _arguments(tool, args)
    if not getattr(tool, "is_async", False):
        return tool.fn(**kwargs)
    coroutine = tool.fn(**kwargs)
    try:
        coroutine.send(None)
    except StopIteration as stop:
        return stop.value
    except RuntimeError as exc:
        # asyncio.get_running_loop()/get_event_loop() fail before the first
        # await in async HTTP clients.  Report the stable boundary instead of
        # a generic worker crash.
        detail = str(exc).lower()
        if "running event loop" in detail or "current event loop" in detail:
            raise WorkerError(
                "requires_event_loop",
                f"{tool.name} needs an asyncio event loop; use FastMCP on a loopback-capable host",
            ) from exc
        raise WorkerError("worker_crashed", f"{type(exc).__name__}: {exc}") from exc
    except Exception as exc:
        raise WorkerError("worker_crashed", f"{type(exc).__name__}: {exc}") from exc
    finally:
        with contextlib.suppress(Exception):
            coroutine.close()
    raise WorkerError(
        "requires_event_loop",
        f"{tool.name} needs an asyncio event loop; use FastMCP on a loopback-capable host",
    )


def _run_worker(server_path: Path, stdin: Any, stdout: Any) -> int:
    module = _load_server(server_path)
    server = getattr(module, "mcp", None)
    if server is None:
        raise WorkerError("server_unavailable", "server module has no mcp instance")
    manager = _manager(server)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        request_id: Any = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise WorkerError("invalid_request", "request must be a JSON object")
            request_id = request.get("id")
            name = request.get("tool")
            if not isinstance(name, str):
                raise WorkerError("invalid_request", "request.tool must be a string")
            args = request.get("args", {})
            if args is None:
                args = {}
            if not isinstance(args, dict):
                raise WorkerError("invalid_arguments", "request.args must be a JSON object")
            tool = manager.get_tool(name)
            if tool is None:
                raise WorkerError("unknown_tool", f"unknown tool: {name}")
            response = {"id": request_id, "ok": True, "result": _invoke(tool, args)}
        except WorkerError as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": exc.code, "message": exc.message}}
        except Exception as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": "worker_crashed",
                                  "message": f"{type(exc).__name__}: {exc}"}}
        stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        stdout.flush()
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fastmcp_worker.py",
        description="Call FastMCP tools without the asyncio stdio transport.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        ("manifest", "print the installed server's tool contract"),
        ("worker", "serve line-delimited JSON tool calls"),
    ):
        command = sub.add_parser(name, help=description)
        command.add_argument("--server", type=Path, required=True)
        command.add_argument("--config-env")
        command.add_argument("--config", type=Path)
        if name == "manifest":
            command.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    args = _parser().parse_args(argv)
    if args.config_env and args.config:
        os.environ[args.config_env] = str(Path(args.config).resolve())
    try:
        if args.command == "manifest":
            data = manifest(args.server)
            if args.output is not None:
                _write_json(args.output, data)
            else:
                sys.stdout.write(json.dumps(data, ensure_ascii=False) + "\n")
                sys.stdout.flush()
            return 0
        if args.command == "worker":
            return _run_worker(args.server, sys.stdin, sys.stdout)
        raise WorkerError("invalid_command", f"unknown command: {args.command}")
    except WorkerError as exc:
        sys.stderr.write(f"{exc.code}: {exc.message}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
