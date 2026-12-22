"""Exercise the loopback server without opening dialogs or processing a video."""

from functools import partial
from http.client import HTTPConnection, RemoteDisconnected
from io import BytesIO
import json
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import app


@pytest.fixture
def local(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("Reprint")
    monkeypatch.setattr(app, "STATIC", tmp_path)
    monkeypatch.setattr(app, "TemporaryDirectory", partial(app.TemporaryDirectory, dir=tmp_path))
    jobs = Mock()
    jobs.JobManager.return_value.status.return_value = {"phase": "idle"}
    jobs.JobManager.return_value.start.return_value = {"phase": "reading"}
    with app.ReprintServer(0, jobs) as server:
        host, port = server.server_address
        assert host == "127.0.0.1"
        worker = Thread(target=server.serve_forever, args=(0.01,))
        worker.start()

        def request(path, method="GET", body=None, **headers):
            conn = HTTPConnection(host, port, timeout=3)
            try:
                conn.request(method, path, body, headers)
                response = conn.getresponse()
                assert not response.getheader("Access-Control-Allow-Origin")
                assert "frame-ancestors 'none'" in response.getheader("Content-Security-Policy")
                data = response.read()
                if response.getheader("Content-Type").startswith("application/json"):
                    data = json.loads(data)
                return response.status, data
            finally:
                conn.close()

        try:
            yield request, jobs, f"{host}:{port}"
        finally:
            server.shutdown()
            worker.join()
    jobs.JobManager.return_value.shutdown.assert_called_once()
    assert not list(tmp_path.glob("reprint-drop-*"))


API = {"X-Reprint": "1", "Content-Type": "application/json"}
DROP = {"X-Reprint": "1", "Content-Type": "application/octet-stream", "X-Filename": "caf%C3%A9%20test.MOV"}


def test_routes(local):
    request, jobs, host = local
    assert request("/") == (200, b"Reprint")
    assert request("/../app.py", **API)[0] == 404
    assert request("/api/status", **API) == (200, {"phase": "idle"})
    data = {"video": "/tmp/example with spaces.mp4"}
    assert request("/api/start", "POST", json.dumps(data), Origin=f"http://{host}",
                   **API) == (200, {"phase": "reading"})
    jobs.JobManager.return_value.start.assert_called_once_with(data)
    jobs.inspect_video.side_effect = ValueError("Missing video")
    assert request("/api/inspect", "POST", "{}", **API) == (400, {"error": "Missing video"})


@pytest.mark.parametrize("action", ["cancel", "reveal"])
def test_job_actions_pass_the_displayed_id_and_report_stale_exports(local, action):
    request, jobs, _ = local
    method = getattr(jobs.JobManager.return_value, action)
    method.side_effect = RuntimeError("This export is no longer current.")
    status, data = request("/api/" + action, "POST", '{"job_id":"previous"}', **API)
    method.assert_called_once_with("previous")
    assert status == 409 and "no longer current" in data["error"]


def test_print_guide_downloads_local_templates(local, monkeypatch):
    request, _, _ = local
    root = Path(__file__).resolve().parent
    monkeypatch.setattr(app, "STATIC", root / "static")
    _, html = request("/")
    guide = html.split(b'<dialog id="help"', 1)[1].split(b"</dialog>", 1)[0]
    for name in ("direct-anim-16mm_v3.pdf", "direct-anim-35mm-4perf_v3.pdf"):
        route = f"/templates/{name}"
        assert f'href="{route}"'.encode() in guide
        assert request(route) == (200, (root / "site" / "templates" / name).read_bytes())
    assert request("/templates/unknown.pdf", **API)[0] == 404
    assert request("/templates/../index.html", **API)[0] == 404


def test_rejects_external_or_malformed_requests_before_start(local):
    request, jobs, _ = local
    assert request("/", Host="foreign.example")[0] == 403
    assert request("/api/status")[0] == 403
    for headers in [{}, {**API, "Origin": "null"}, {**API, "Origin": "https://other.example"},
                    {**API, "Host": "localhost:1"}]:
        assert request("/api/start", "POST", "{}", **headers)[0] == 403
    assert request("/api/start", "POST", "{}", **{"X-Reprint": "1"})[0] == 400
    for body in ["[]", "invalid", " " * 65537]:
        assert request("/api/start", "POST", body, **API)[0] == 400
    jobs.JobManager.return_value.start.assert_not_called()


def test_drop_and_export(local):
    request, jobs, _ = local
    jobs.inspect_video.return_value = {"path": "private", "frames": 15}
    contents = b"movie" * 300_000
    status, clip = request("/api/drop", "POST", contents, **DROP)
    assert status == 200 and clip["drop_id"]
    assert clip["path"] == "café test.MOV" and clip["frames"] == 15
    path = Path(jobs.inspect_video.call_args.args[0]["path"])
    assert path.name == clip["path"] and path.read_bytes() == contents
    data = {"path": "/ignore/me", "drop_id": clip["drop_id"]}
    assert request("/api/start", "POST", json.dumps(data), **API)[0] == 200
    jobs.JobManager.return_value.start.assert_called_once_with({**data, "path": str(path)})
    jobs.JobManager.return_value.status.return_value = {"phase": "extracting"}
    assert request("/api/drop", "POST", b"other", **DROP)[0] == 409
    assert request("/api/discard", "POST", json.dumps(data), **API)[0] == 200
    assert path.is_file()


def test_replace_and_discard(local, tmp_path):
    request, jobs, _ = local
    jobs.inspect_video.side_effect = [{}, ValueError("Invalid video"), {}]
    _, old = request("/api/drop", "POST", b"first", **DROP)
    path = Path(jobs.inspect_video.call_args.args[0]["path"])
    assert request("/api/drop", "POST", b"invalid", **DROP)[0] == 400
    assert path.read_bytes() == b"first"
    assert list(tmp_path.glob("reprint-drop-*")) == [path.parent]
    _, new = request("/api/drop", "POST", b"second", **DROP)
    assert not path.parent.exists() and new["drop_id"] != old["drop_id"]
    assert request("/api/start", "POST", json.dumps(old), **API)[0] == 400
    request("/api/discard", "POST", json.dumps(old), **API)
    assert request("/api/start", "POST", json.dumps(new), **API)[0] == 200
    request("/api/discard", "POST", json.dumps(new), **API)
    assert not list(tmp_path.glob("reprint-drop-*"))
    assert request("/api/start", "POST", json.dumps(new), **API)[0] == 400


def test_invalid_drops(local, monkeypatch):
    request, jobs, _ = local
    assert request("/api/drop", "POST", b"a", **API)[0] == 400
    assert request("/api/drop", "POST", b"a", Origin="null", **DROP)[0] == 403
    assert request("/api/drop", "POST", b"", **DROP)[0] == 400
    for name in ("", "..", "..%2Fout.mp4", "%5Cescape.mov", "nul%00.mp4"):
        assert request("/api/drop", "POST", b"a", **{**DROP, "X-Filename": name})[0] == 400
    monkeypatch.setattr(app.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024**3))
    status, data = request("/api/drop", "POST", b"a", **DROP)
    assert status == 400 and "disk space" in data["error"]
    jobs.inspect_video.assert_not_called()


def test_interrupted_drop(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "TemporaryDirectory", partial(app.TemporaryDirectory, dir=tmp_path))
    jobs = Mock()
    jobs.JobManager.return_value.status.return_value = {"phase": "idle"}
    with app.ReprintServer(0, jobs) as server:
        with pytest.raises(ValueError, match="interrupted"):
            server.receive_video("frame.mp4", 100, BytesIO(b"short"))
        assert not list(tmp_path.iterdir())
        jobs.inspect_video.assert_not_called()


def test_browser_disconnect_after_inspection(local, monkeypatch):
    request, jobs, _ = local
    jobs.inspect_video.return_value = {}
    monkeypatch.setattr(app.Handler, "reply", Mock(side_effect=BrokenPipeError))
    with pytest.raises(RemoteDisconnected):
        request("/api/drop", "POST", b"movie", **DROP)
    assert not Path(jobs.inspect_video.call_args.args[0]["path"]).exists()


def test_picker_cancel_and_path(local, monkeypatch):
    request, _, _ = local
    monkeypatch.setattr(app.sys, "platform", "darwin")
    run = Mock(return_value=SimpleNamespace(stdout="\n", returncode=0))
    monkeypatch.setattr(app.subprocess, "run", run)
    assert request("/api/pick", "POST", '{"kind":"bogus"}', **API)[0] == 400
    run.assert_not_called()
    assert request("/api/pick", "POST", '{"kind":"video"}', **API) == (200, {"path": ""})
    run.return_value.stdout = "/tmp/test folder/\n"
    assert request("/api/pick", "POST", '{"kind":"folder"}', **API) == (200, {"path": "/tmp/test folder/"})
