from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1]
LIB = LOCAL.parent / "_lib"
WORKER = LIB / "fastmcp_worker.py"

try:
    import mcp.types  # noqa: F401
    HAS_MCP = True
except Exception:
    HAS_MCP = False


FAKE_SERVER = textwrap.dedent('''
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("fake-server")

    @mcp.tool()
    def echo(text: str) -> dict:
        """Echo one string."""
        return {"answer": text}

    @mcp.tool()
    async def local_async() -> dict:
        """An async tool that never awaits."""
        return {"answer": "local"}

    @mcp.tool()
    async def needs_loop() -> dict:
        """An async tool that really needs an event loop."""
        import asyncio
        await asyncio.sleep(0)
        return {"answer": "loop"}

    @mcp.tool()
    async def needs_running_loop() -> dict:
        """An async tool whose HTTP client probes the running loop first."""
        import asyncio
        asyncio.get_running_loop()
        return {"answer": "loop"}
''')


@unittest.skipUnless(HAS_MCP, "mcp SDK is not installed")
class FastMCPWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.server = Path(cls.temp.name) / "server.py"
        cls.server.write_text(FAKE_SERVER, encoding="utf-8")

    def run_worker(self, request: dict) -> dict:
        result = subprocess.run(
            [sys.executable, str(WORKER), "worker", "--server", str(self.server)],
            input=json.dumps(request) + "\n", capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, result.stdout)
        return json.loads(lines[0])

    def test_manifest_marks_tools_callable_without_a_loop(self):
        result = subprocess.run(
            [sys.executable, str(WORKER), "manifest", "--server", str(self.server)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["contract_version"], 1)
        self.assertEqual(data["server"], "fake-server")
        names = {tool["name"] for tool in data["tools"]}
        self.assertEqual(names, {"echo", "local_async", "needs_loop", "needs_running_loop"})
        for tool in data["tools"]:
            self.assertFalse(tool["async"])
            self.assertEqual(tool["inputSchema"]["type"], "object")

    def test_sync_tool_runs_without_an_event_loop(self):
        response = self.run_worker({"id": 1, "tool": "echo", "args": {"text": "hi"}})
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"], {"answer": "hi"})

    def test_async_tool_without_await_runs_without_an_event_loop(self):
        response = self.run_worker({"id": 2, "tool": "local_async", "args": {}})
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"], {"answer": "local"})

    def test_async_tool_that_awaits_returns_a_stable_error(self):
        response = self.run_worker({"id": 3, "tool": "needs_loop", "args": {}})
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "requires_event_loop")

    def test_async_tool_probing_the_running_loop_returns_a_stable_error(self):
        response = self.run_worker({"id": 5, "tool": "needs_running_loop", "args": {}})
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "requires_event_loop")

    def test_unknown_tool_is_reported(self):
        response = self.run_worker({"id": 4, "tool": "missing", "args": {}})
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "unknown_tool")


if __name__ == "__main__":
    unittest.main()
