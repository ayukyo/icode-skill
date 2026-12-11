from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

LOCAL = Path(__file__).resolve().parents[1]

try:
    import mcp.types  # noqa: F401
    HAS_MCP = True
except Exception:
    HAS_MCP = False

sys.path.insert(0, str(LOCAL.parent / "_lib"))
try:
    from find_node import find_node_npx
    NODE = find_node_npx()[0] or shutil.which("node")
except Exception:
    NODE = shutil.which("node")

PROXY = LOCAL.parent / "_lib" / "node-proxy"
SDK = PROXY / "node_modules" / "@modelcontextprotocol" / "sdk" / "package.json"


@unittest.skipUnless(
    HAS_MCP and NODE and SDK.is_file(),
    "node proxy test needs mcp SDK, Node and npm-installed proxy dependencies",
)
class NodeProxyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.source = self.home / "source"
        self.source.mkdir()
        (self.source / "compile_commands.json").write_text("[]", encoding="utf-8")
        (self.source / "sample.txt").write_text("local needle\n", encoding="utf-8")
        mapping = {}
        for module in ("workspace", "evidence", "index", "health", "policy"):
            config = self.home / f"{module}.json"
            config.write_text(json.dumps({
                "allowed_roots": [str(self.source)],
                "trusted_server_roots": [],
                "data_dir": str(self.home / "index-data"),
            }), encoding="utf-8")
            mapping[module] = str(config)
        self.profile = self.home / "profile.json"
        self.profile.write_text(json.dumps({"module_configs": mapping}), encoding="utf-8")
        # Intentionally missing: the proxy must regenerate from cli.py, so a
        # pure skill sync cannot leave it with a stale/absent schema file.
        self.schema = self.home / "missing-tools_schema.json"

        env = {
            key: value for key, value in os.environ.items()
            if key not in {
                "ICODE_WORKSPACE_CONFIG", "ICODE_EVIDENCE_CONFIG",
                "ICODE_LOCAL_INDEX_CONFIG", "ICODE_MCP_HEALTH_CONFIG",
                "ICODE_MCP_POLICY_CONFIG",
            }
        }
        env.update({
            "ICODE_LOCAL_TARGET": str(LOCAL),
            "ICODE_LOCAL_PYTHON": sys.executable,
            "ICODE_LOCAL_CLI": str(LOCAL / "cli.py"),
            "ICODE_LOCAL_SCHEMA": str(self.schema),
            "ICODE_LOCAL_CONFIG": str(self.profile),
            "ICODE_LOCAL_WORKER_TIMEOUT_SECONDS": "30",
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        self.process = subprocess.Popen(
            [NODE, str(PROXY / "src" / "server.mjs")],
            cwd=str(LOCAL), env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        self.lines = queue.Queue()
        self.errors: list[str] = []
        threading.Thread(target=self._pump, args=(self.process.stdout, self.lines),
                         daemon=True).start()
        threading.Thread(target=self._pump, args=(self.process.stderr, None),
                         daemon=True).start()
        self.next_id = 0

    def _pump(self, stream, target):
        for line in stream:
            if target is not None:
                target.put(line)
            else:
                self.errors.append(line)

    def close(self):
        if self.process is None:
            return
        with contextlib.suppress(Exception):
            self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        for stream in (self.process.stdout, self.process.stderr):
            with contextlib.suppress(Exception):
                stream.close()
        self.process = None

    def tearDown(self):
        self.close()

    def request(self, method, params=None, timeout=20):
        self.next_id += 1
        payload = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()
        while True:
            try:
                line = self.lines.get(timeout=timeout)
            except queue.Empty:
                raise AssertionError(
                    f"timeout waiting for {method}; stderr={''.join(self.errors)[-1200:]}")
            message = json.loads(line)
            if message.get("id") == payload["id"]:
                return message

    def notify(self, method, params=None):
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()

    def call(self, name, arguments):
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def test_initialize_list_and_calls(self):
        init = self.request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "icode-node-proxy-test", "version": "1.0"},
        })
        self.assertEqual(init["result"]["serverInfo"]["name"], "icode-local")
        self.notify("notifications/initialized")

        listed = self.request("tools/list", {})
        tools = listed["result"]["tools"]
        names = {tool["name"] for tool in tools}
        self.assertEqual(len(tools), 28)
        self.assertIn("workspace_inspect_build_inputs", names)
        self.assertIn("health_probe_python_server", names)

        static = self.call("describe_capabilities", {})
        self.assertFalse(static["result"].get("isError"))
        self.assertEqual(
            static["result"]["structuredContent"]["answer"]["server"], "icode-local")

        build = self.call("workspace_inspect_build_inputs", {"path": str(self.source)})
        self.assertFalse(build["result"].get("isError"))
        self.assertEqual(
            build["result"]["structuredContent"]["answer"]["entry_count"], 0)

        async_call = self.call("health_probe_python_server", {"server_dir": str(self.source)})
        self.assertTrue(async_call["result"]["isError"])
        self.assertEqual(
            json.loads(async_call["result"]["content"][0]["text"])["error_code"],
            "requires_event_loop")

        unknown = self.call("missing_tool", {})
        self.assertTrue(unknown["result"]["isError"])
        self.assertEqual(
            json.loads(unknown["result"]["content"][0]["text"])["error_code"],
            "unknown_tool")


if __name__ == "__main__":
    unittest.main()
