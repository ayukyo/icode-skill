from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

LOCAL = Path(__file__).resolve().parents[1]

try:  # The unit tests below do not need the SDK; the integration tests do.
    import mcp.types  # noqa: F401
    HAS_MCP = True
except Exception:
    HAS_MCP = False


def load_cli():
    spec = importlib.util.spec_from_file_location("icode_local_cli_under_test", LOCAL / "cli.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeTool:
    def __init__(self, name: str, parameters: dict | None = None,
                 output_schema: dict | None = None, annotations=None) -> None:
        self.name = name
        self.description = name
        self.parameters = parameters or {"type": "object", "properties": {}}
        self.output_schema = output_schema
        self.annotations = annotations


def echo(text: str):
    return {"answer": text, "confidence": 1.0}


async def slow():
    return {"answer": "slow", "confidence": 1.0}


def noisy():
    print("noise")
    return {"answer": "noisy", "confidence": 1.0}


def broken():
    return {"error_code": "bad", "error": "nope", "confidence": None}


TOOLS = [
    FakeTool("echo", {"type": "object", "properties": {"text": {"type": "string"}},
                      "required": ["text"]}),
    FakeTool("slow"),
    FakeTool("noisy"),
    FakeTool("broken"),
]


def fake_server():
    return types.SimpleNamespace(
        mcp=types.SimpleNamespace(
            _tool_manager=types.SimpleNamespace(list_tools=lambda: list(TOOLS))),
        echo=echo,
        slow=slow,
        noisy=noisy,
        broken=broken,
    )


class CliUnitTests(unittest.TestCase):
    def setUp(self):
        self.cli = load_cli()
        self.server = fake_server()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest_path = self.root / "manifest.json"
        self.manifest_path.write_text(json.dumps({
            "server": "icode-local",
            "api_key_required": False,
            "purpose": "test",
            "tools": [
                {"name": name, "read_only": True, "deterministic": True, "network": False}
                for name in ("broken", "echo", "noisy", "slow")
            ],
        }), encoding="utf-8")

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.cli.main(list(argv), server=self.server,
                                 manifest_path=self.manifest_path)
        return code, out.getvalue(), err.getvalue()

    def payload(self, output):
        return json.loads(output)

    def test_list_marks_async_and_policy(self):
        code, output, _ = self.run_cli("--compact", "list")
        self.assertEqual(code, 0)
        rows = {row["name"]: row for row in self.payload(output)}
        self.assertTrue(rows["slow"]["async"])
        self.assertFalse(rows["echo"]["async"])
        self.assertTrue(rows["echo"]["read_only"])
        self.assertFalse(rows["echo"]["network"])

    def test_schema_contains_input_schema(self):
        code, output, _ = self.run_cli("--compact", "schema", "echo")
        self.assertEqual(code, 0)
        schema = self.payload(output)
        self.assertEqual(schema["inputSchema"]["required"], ["text"])
        self.assertEqual(schema["name"], "echo")

    def test_call_success(self):
        code, output, _ = self.run_cli("--compact", "call", "echo",
                                       "--args-json", '{"text": "hi"}')
        self.assertEqual(code, 0)
        self.assertEqual(self.payload(output)["answer"], "hi")

    def test_call_unknown_tool(self):
        code, output, _ = self.run_cli("--compact", "call", "missing")
        self.assertEqual(code, 2)
        self.assertEqual(self.payload(output)["error_code"], "unknown_tool")

    def test_call_async_requires_event_loop(self):
        code, output, _ = self.run_cli("--compact", "call", "slow")
        self.assertEqual(code, 1)
        self.assertEqual(self.payload(output)["error_code"], "requires_event_loop")

    def test_call_tool_error_exits_one(self):
        code, output, _ = self.run_cli("--compact", "call", "broken")
        self.assertEqual(code, 1)
        self.assertEqual(self.payload(output)["error_code"], "bad")

    def test_call_missing_argument(self):
        code, output, _ = self.run_cli("--compact", "call", "echo")
        self.assertEqual(code, 2)
        self.assertEqual(self.payload(output)["error_code"], "invalid_arguments")

    def test_stdout_is_protected_from_tool_prints(self):
        code, output, error = self.run_cli("--compact", "call", "noisy")
        self.assertEqual(code, 0)
        self.assertEqual(self.payload(output)["answer"], "noisy")
        self.assertIn("noise", error)

    def test_args_file(self):
        path = self.root / "args.json"
        path.write_text('{"text": "from-file"}', encoding="utf-8")
        code, output, _ = self.run_cli("--compact", "call", "echo", "--args-file", str(path))
        self.assertEqual(code, 0)
        self.assertEqual(self.payload(output)["answer"], "from-file")

    def test_dump_manifest_has_schemas(self):
        code, output, _ = self.run_cli("--compact", "dump-manifest")
        self.assertEqual(code, 0)
        data = self.payload(output)
        rows = {row["name"]: row for row in data["tools"]}
        self.assertEqual(data["contract_version"], 1)
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows["slow"]["async"])
        self.assertTrue(all(isinstance(row["inputSchema"], dict) for row in data["tools"]))

    def test_manifest_drift_fails_closed(self):
        path = self.root / "drift.json"
        path.write_text(json.dumps({
            "server": "icode-local", "api_key_required": False, "purpose": "test",
            "tools": [{"name": "echo", "read_only": True,
                       "deterministic": True, "network": False}],
        }), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.cli.main(["--compact", "list"], server=self.server,
                                 manifest_path=path)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["error_code"], "manifest_drift")

    def test_config_is_restored_after_call(self):
        with mock.patch.dict(os.environ, {"ICODE_LOCAL_CONFIG": "before"}):
            code, _, _ = self.run_cli("--config", str(self.root / "profile.json"),
                                      "--compact", "list")
            self.assertEqual(code, 0)
            self.assertEqual(os.environ["ICODE_LOCAL_CONFIG"], "before")

    def test_worker_round_trip(self):
        requests = "\n".join([
            '{"id": 1, "tool": "echo", "args": {"text": "worker"}}',
            '{"id": 2, "tool": "missing", "args": {}}',
            '{"id": 3, "tool": "broken", "args": {}}',
        ]) + "\n"
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(requests)):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = self.cli.main(["worker"], server=self.server,
                                     manifest_path=self.manifest_path)
        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(rows[0]["id"], 1)
        self.assertTrue(rows[0]["ok"])
        self.assertEqual(rows[0]["result"]["answer"], "worker")
        self.assertEqual(rows[1]["id"], 2)
        self.assertFalse(rows[1]["ok"])
        self.assertEqual(rows[1]["error"]["code"], "unknown_tool")
        self.assertEqual(rows[2]["id"], 3)
        self.assertTrue(rows[2]["ok"])
        self.assertEqual(rows[2]["result"]["error_code"], "bad")


@unittest.skipUnless(HAS_MCP, "mcp SDK is not installed")
class CliIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.cli = load_cli()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.profile = self.root / "profile.json"
        self.profile.write_text('{"module_configs": {}}', encoding="utf-8")

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_real_list(self):
        code, output, _ = self.run_cli("--compact", "list")
        self.assertEqual(code, 0)
        rows = {row["name"]: row for row in json.loads(output)}
        self.assertEqual(len(rows), 28)
        self.assertIn("workspace_describe_capabilities", rows)
        self.assertTrue(rows["health_probe_python_server"]["async"])

    def test_real_call(self):
        code, output, _ = self.run_cli("--config", str(self.profile),
                                       "--compact", "call", "describe_capabilities")
        self.assertEqual(code, 0)
        answer = json.loads(output)["answer"]
        self.assertEqual(answer["server"], "icode-local")
        self.assertTrue(answer["lazy_modules"])

    def test_real_schema(self):
        code, output, _ = self.run_cli("--compact", "schema",
                                       "workspace_inspect_workspace")
        self.assertEqual(code, 0)
        schema = json.loads(output)
        self.assertIn("path", schema["inputSchema"]["properties"])

    def test_real_dump_manifest(self):
        code, output, _ = self.run_cli("--compact", "dump-manifest")
        self.assertEqual(code, 0)
        data = json.loads(output)
        rows = {row["name"]: row for row in data["tools"]}
        self.assertEqual(data["contract_version"], 1)
        self.assertEqual(len(rows), 28)
        self.assertFalse(data["api_key_required"])
        self.assertTrue(rows["health_probe_python_server"]["async"])
        self.assertTrue(all(isinstance(row["inputSchema"], dict) for row in data["tools"]))

    def test_real_worker(self):
        requests = '{"id": 7, "tool": "describe_capabilities", "args": {}}\n'
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(requests)):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = self.cli.main(["--config", str(self.profile), "worker"])
        self.assertEqual(code, 0)
        row = json.loads(out.getvalue())
        self.assertEqual(row["id"], 7)
        self.assertTrue(row["ok"])
        self.assertEqual(row["result"]["answer"]["server"], "icode-local")


if __name__ == "__main__":
    unittest.main()
