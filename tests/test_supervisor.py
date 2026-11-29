import sys

import pytest

from dragshift import app, autostart, logs, supervisor


def _run(monkeypatch, codes):
    calls = []

    def fake_call(cmd, cwd=None):
        calls.append(cmd)
        return codes[len(calls) - 1]

    monkeypatch.setattr(supervisor.subprocess, "call", fake_call)
    monkeypatch.setattr(supervisor, "RESTART_DELAY", 0)
    return supervisor.watch(), len(calls)


def test_restarts_after_crash_then_stops_on_quit(monkeypatch):
    assert _run(monkeypatch, [1, -1073741819, 0]) == (0, 3)


def test_already_running_stops_supervisor(monkeypatch):
    assert _run(monkeypatch, [supervisor.ALREADY_RUNNING]) == (0, 1)


def test_gives_up_on_crash_loop(monkeypatch):
    code, calls = _run(monkeypatch, [1] * 20)
    assert code == 1 and calls == supervisor.MAX_CRASHES


def test_launch_command_uses_windowless_launcher():
    cmd = autostart.launch_command()
    assert cmd[-1].endswith("DragShift.pyw")
    assert "pythonw" in cmd[0].lower() or not cmd[0].lower().endswith("python.exe")


def test_double_clicking_the_executable_starts_the_supervisor(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(logs, "setup_logging", lambda: None)
    monkeypatch.setattr(supervisor, "watch", lambda: 17)
    monkeypatch.setattr(app, "QApplication", lambda *_: pytest.fail("supervisor was skipped"))

    assert app.main(["DragShift.exe"]) == 17
