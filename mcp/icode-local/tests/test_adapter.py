from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

LOCAL = Path(__file__).resolve().parents[1]

try:
    import mcp.types  # noqa: F401
    HAS_MCP = True
except Exception:
    HAS_MCP = False


def load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, LOCAL / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = load("icode_local_adapter_under_test", "adapter.py")
        cls.cli = load("icode_local_cli_contract_under_test", "cli.py")

    def test_contract_version_matches_cli(self):
        self.assertEqual(self.adapter.CONTRACT_VERSION, self.cli.CONTRACT_VERSION)

    def test_selection_matrix(self):
        ok = {"available": True, "status": "observed"}
        blocked = {"available": False, "status": "blocked"}
        unknown = {"available": False, "status": "timeout"}
        cases = [
            (True, ok, False, "fastmcp", "loopback_available"),
            (True, blocked, True, "node", "loopback_blocked"),
            (True, blocked, False, "cli", "loopback_blocked_no_node"),
            (True, unknown, True, "node", "loopback_timeout"),
            (True, unknown, False, "cli", "loopback_timeout_no_node"),
            (False, ok, True, "none", "python_missing"),
        ]
        for python_ok, loopback, node_ready, expected, reason in cases:
            with self.subTest(expected=expected, reason=reason):
                decision = self.adapter.select_adapter(python_ok, loopback, node_ready)
                self.assertEqual(decision["adapter"], expected)
                self.assertEqual(decision["reason"], reason)

    def test_overrides(self):
        blocked = {"available": False, "status": "blocked"}
        ok = {"available": True, "status": "observed"}
        self.assertEqual(
            self.adapter.select_adapter(True, blocked, False, "fastmcp")["adapter"],
            "fastmcp")
        self.assertEqual(
            self.adapter.select_adapter(True, ok, False, "cli")["adapter"], "cli")
        self.assertEqual(
            self.adapter.select_adapter(True, ok, True, "node")["adapter"], "node")
        with self.assertRaises(self.adapter.AdapterError):
            self.adapter.select_adapter(True, ok, False, "node")
        with self.assertRaises(self.adapter.AdapterError):
            self.adapter.select_adapter(False, ok, True, "fastmcp")
        with self.assertRaises(self.adapter.AdapterError):
            self.adapter.select_adapter(True, ok, True, "bogus")

    def test_npm_command_prefers_node_plus_npm_cli_js(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            node = root / "node.exe"
            node.write_bytes(b"")
            npm_cli = root / "node_modules" / "npm" / "bin" / "npm-cli.js"
            npm_cli.parent.mkdir(parents=True)
            npm_cli.write_text("// npm", encoding="utf-8")
            command = self.adapter.npm_command(str(node), windows=True)
            self.assertEqual(command, [str(node.resolve()), str(npm_cli.resolve())])

    def test_npm_command_windows_cmd_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            node = root / "node.exe"
            node.write_bytes(b"")
            npm_cmd = root / "npm.cmd"
            npm_cmd.write_text("@echo off\n", encoding="utf-8")
            command = self.adapter.npm_command(str(node), windows=True)
            self.assertIsNotNone(command)
            self.assertEqual(command[0], os.environ.get("COMSPEC") or "cmd.exe")
            self.assertEqual(command[1], "/c")
            self.assertEqual(command[2], str(npm_cmd.resolve()))

    def test_npm_command_posix_wrapper(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            node = root / "node"
            node.write_bytes(b"")
            npm = root / "npm"
            npm.write_text("#!/bin/sh\n", encoding="utf-8")
            command = self.adapter.npm_command(str(node), windows=False)
            self.assertEqual(command, [str(npm.resolve())])

    def test_npm_command_without_node(self):
        self.assertIsNone(self.adapter.npm_command(None))

    def test_build_node_entry(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary).resolve()
            proxy = target / "proxy"
            (proxy / "src").mkdir(parents=True)
            (proxy / "src" / "server.mjs").write_text("// proxy", encoding="utf-8")
            (target / "tools_schema.json").write_text("{}", encoding="utf-8")
            entry = self.adapter.build_node_entry(
                target, node="C:/node/node.exe", python="C:/venv/python.exe",
                proxy_dir=proxy)
            self.assertEqual(entry["command"], "C:/node/node.exe")
            self.assertEqual(entry["args"], [str(proxy / "src" / "server.mjs")])
            self.assertEqual(entry["cwd"], str(target))
            self.assertEqual(entry["env"]["ICODE_LOCAL_PYTHON"], "C:/venv/python.exe")
            self.assertEqual(entry["env"]["ICODE_LOCAL_CONFIG"], str(target / "config.json"))
            self.assertEqual(entry["env"]["ICODE_LOCAL_SCHEMA"], str(target / "tools_schema.json"))
            self.assertEqual(entry["env"]["ICODE_LOCAL_TARGET"], str(target))

    def test_entry_output_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary).resolve()
            proxy = target / "proxy"
            (proxy / "src").mkdir(parents=True)
            (proxy / "src" / "server.mjs").write_text(
                "// proxy", encoding="utf-8")
            (target / "tools_schema.json").write_text("{}", encoding="utf-8")
            output = target / "entry.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = self.adapter.main([
                    "entry", "--target", str(target), "--node", "C:/node.exe",
                    "--python", "C:/python.exe", "--proxy", str(proxy),
                    "--output", str(output),
                ])
            self.assertEqual(code, 0)
            data = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(data["command"], "C:/node.exe")
            self.assertEqual(data["env"]["ICODE_LOCAL_PYTHON"], "C:/python.exe")

    def test_build_node_entry_requires_schema(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary).resolve()
            proxy = target / "proxy"
            (proxy / "src").mkdir(parents=True)
            (proxy / "src" / "server.mjs").write_text("// proxy", encoding="utf-8")
            with self.assertRaises(self.adapter.AdapterError):
                self.adapter.build_node_entry(
                    target, node="C:/node/node.exe", proxy_dir=proxy)


@unittest.skipUnless(HAS_MCP, "mcp SDK is not installed")
class AdapterSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = load("icode_local_adapter_schema_under_test", "adapter.py")

    def test_write_schema(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "tools_schema.json"
            result = self.adapter.write_schema(LOCAL, output=output)
            self.assertTrue(result["ok"])
            self.assertEqual(result["tools"], 28)
            data = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(data["contract_version"], 1)
            self.assertEqual(data["server"], "icode-local")
            self.assertEqual(len(data["tools"]), 28)


if __name__ == "__main__":
    unittest.main()
