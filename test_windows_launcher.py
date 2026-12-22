"""Check the Windows quit guard without opening a tray or browser."""

from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import launcher


@pytest.mark.parametrize("exporting,confirm,close", [
    (False, False, True),
    (True, False, False),
    (True, True, True),
])
def test_windows_quit_guard(monkeypatch, exporting, confirm, close):
    server = SimpleNamespace(source_lock=Lock(), closing=False, exporting=lambda: exporting)
    prompt = Mock(return_value=confirm)
    monkeypatch.setattr(launcher, "alert", prompt)
    assert launcher.allow_quit(server) is close
    assert server.closing is close
    assert not server.source_lock.locked()
    assert prompt.called is exporting
    if exporting:
        assert prompt.call_args.kwargs == {"confirm": True}


def test_windows_quit_during_load(monkeypatch):
    server = SimpleNamespace(source_lock=Lock(), closing=False)
    monkeypatch.setattr(launcher, "alert", Mock())
    with server.source_lock:
        assert not launcher.allow_quit(server)
    assert not server.closing


def test_windows_smoke_failure_logs_without_ui(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "running_server", Mock(side_effect=OSError("startup error")))
    monkeypatch.setattr(launcher, "alert", Mock(side_effect=AssertionError("unexpected dialog")))
    log = tmp_path / "Reprint smoke.log"
    assert launcher.main(["--smoke-test", str(log)]) == 1
    assert "startup error" in log.read_text(encoding="utf-8")
