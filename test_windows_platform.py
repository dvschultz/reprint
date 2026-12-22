"""Windows integration points, exercised without launching a dialog or an external app."""

from io import BytesIO
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

import app
import jobs
import presets
import video


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)


def test_bundled_video_commands(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    tools = tmp_path / "tools"
    tools.mkdir()
    probe = tools / "ffprobe.exe"
    ffmpeg = tools / "ffmpeg.exe"
    probe.touch()
    assert jobs.config()["missing"] == ["ffmpeg"]
    with pytest.raises(ValueError, match="ffmpeg"):
        video._run(jobs.SAMPLE, "ffmpeg", [])
    ffmpeg.touch()
    config = jobs.config()
    assert config["platform"] == "win32" and config["picker"] and not config["missing"]
    run = Mock(return_value=subprocess.CompletedProcess([], 0, b"ok"))
    monkeypatch.setattr(subprocess, "run", run)
    for program in (probe, ffmpeg):
        assert video._run(jobs.SAMPLE, program.stem, []) == b"ok"
        assert run.call_args.args[0][0] == str(program)
        assert run.call_args.kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW

    directory = tmp_path / "export"
    directory.mkdir()
    proc = Mock(returncode=0)
    proc.poll.return_value = 0
    proc.communicate.side_effect = [subprocess.TimeoutExpired("ffmpeg", 0.2), (b"", b"")]

    def launch(*args, **kwargs):
        (directory / "frame_0000000001.png").touch()
        return proc

    popen = Mock(side_effect=launch)
    monkeypatch.setattr(subprocess, "Popen", popen)
    progress = []
    video.extract(jobs.SAMPLE, directory, 1, progress.append, lambda: False)
    assert progress == [1]
    assert popen.call_args.args[0][0] == str(ffmpeg)
    assert popen.call_args.kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW


def test_windows_picker(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    path = r"C:\Videos\試験 & 100% $HOME.mov"
    run = Mock(return_value=subprocess.CompletedProcess([], 0, path))
    monkeypatch.setattr(subprocess, "run", run)
    assert app.pick_path("video") == path
    command = run.call_args.args[0]
    assert Path(command[0]) == tmp_path / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    assert "-STA" in command and "OpenFileDialog" in command[-1]
    assert path not in command[-1]
    assert run.call_args.kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert run.call_args.kwargs["encoding"] == "utf-8"
    run.return_value.stdout = ""
    assert app.pick_path("folder") == ""
    assert "FolderBrowserDialog" in run.call_args.args[0][-1]
    run.return_value.returncode = 1
    with pytest.raises(ValueError, match="Paste"):
        app.pick_path("video")


def test_windows_folders(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert presets.presets_file() == tmp_path / "Reprint" / "presets.json"
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    manager = jobs.JobManager()
    run = Mock()
    monkeypatch.setattr(manager, "run", run)
    manager.start(dict(path=str(jobs.SAMPLE)))
    manager.worker.join()
    assert run.call_args.args[1] == tmp_path / "Videos"
    startfile = Mock()
    monkeypatch.setattr(jobs.os, "startfile", startfile, raising=False)
    manager.update(phase="done", folder=str(tmp_path))
    manager.reveal(manager.status()["job_id"])
    startfile.assert_called_once_with(tmp_path)


def test_windows_drop_names():
    with app.ReprintServer(0, Mock()) as server:
        for unsafe in ("C:clip.mp4", "clip.mov:stream", "CON.mp4", "nul", "Com1 .avi", "LPT²",
                       "clip.mp4.", "clip.mp4 ", "bad?.mov"):
            with pytest.raises(ValueError, match="valid filename"):
                server.receive_video(unsafe, 1, BytesIO(b"x"))


def test_drop_discard_during_preview():
    backend = Mock()
    backend.inspect_video.return_value = {}
    backend.JobManager.return_value.status.return_value = {"phase": "idle"}
    with app.ReprintServer(0, backend) as server:
        data = server.receive_video("Video.mov", 3, BytesIO(b"abc"))
        source = server.drop_path

        def preview(request):
            server.discard(request)
            assert not server.drop_id
            return Path(request["path"]).read_bytes()

        backend.thumbnails.side_effect = preview
        assert server.preview(data) == b"abc"
        assert not source.exists()


def test_windowed_logging(monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)
    handler = app.Handler.__new__(app.Handler)
    handler.requestline = "GET /invalid HTTP/1.1"
    handler.log_request(400)
