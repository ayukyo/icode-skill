"""The loopback guard must fail fast instead of hanging the MCP server."""
import importlib.util
from pathlib import Path
import threading

import pytest

ROOT = Path(__file__).resolve().parents[1]


def guard_module():
    spec = importlib.util.spec_from_file_location(
        "test_loopback_guard", ROOT / "mcp/_lib/environment_diagnostics.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DummySocket:
    def close(self):
        pass


def test_non_windows_host_does_not_require_loopback():
    assert guard_module().probe_loopback(windows=False)["status"] == "not_required"


def test_healthy_loopback_is_observed_and_does_not_exit(monkeypatch):
    guard = guard_module()
    monkeypatch.setattr(guard.socket, "socketpair", lambda: (DummySocket(), DummySocket()))
    assert guard.probe_loopback(windows=True)["status"] == "observed"
    guard.ensure_event_loop_support(windows=True)


def test_hanging_socketpair_is_reported_as_blocked_timeout(monkeypatch, capsys):
    guard = guard_module()
    blocker = threading.Event()
    monkeypatch.setattr(guard.socket, "socketpair", blocker.wait)
    status = guard.probe_loopback(timeout=0.05, windows=True)
    assert status == {"available": False, "status": "blocked", "error": "timeout"}
    with pytest.raises(SystemExit) as error:
        guard.ensure_event_loop_support(timeout=0.05, windows=True)
    assert error.value.code == 78
    assert guard.LOOPBACK_BLOCKED_CODE in capsys.readouterr().err


def test_socketpair_error_is_reported_without_echoing_the_exception(monkeypatch):
    guard = guard_module()

    def refuse():
        raise OSError("secret path never-echo")

    monkeypatch.setattr(guard.socket, "socketpair", refuse)
    status = guard.probe_loopback(windows=True)
    assert status["status"] == "blocked" and status["error"] == "OSError"
    assert "never-echo" not in str(status)
