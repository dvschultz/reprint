"""Video-to-sheet integration, including publication and cancellation."""

import shutil
import sys
from threading import Event

import pytest
from PIL import Image
from pypdf import PdfReader

import jobs


@pytest.mark.parametrize("mode", ["16mm", "35mm"])
def test_film_fit(mode):
    assert jobs.sheet({"mode": mode}).fit == "stretch"
    for fit in ("stretch", "pad", "crop"):
        assert jobs.sheet({"mode": mode, "fit": fit}).fit == fit
    with pytest.raises(ValueError, match="Invalid fit"):
        jobs.sheet({"mode": mode, "fit": "zoom"})


@pytest.mark.parametrize("quote", ["'", '"'])
def test_quoted_paths(tmp_path, quote):
    path = tmp_path / "Artist's print.mov"
    assert jobs.local_path(f" {quote}{path}{quote} ") == path.resolve()
    assert jobs.local_path(str(path)) == path.resolve()
    other = '"' if quote == "'" else "'"
    for invalid in (quote, f"{quote}{path}", f"{quote}{path}{other}"):
        with pytest.raises(ValueError, match="closing quote"):
            jobs.local_path(invalid)


@pytest.mark.skipif(sys.platform == "win32", reason="macOS app bundle layout")
def test_sample_in_symlinked_bundle_defaults_to_movies(tmp_path, monkeypatch):
    resources = tmp_path / "Reprint.app/Contents/Resources/static"
    resources.mkdir(parents=True)
    sample = resources / "sample.mp4"
    sample.touch()
    link = tmp_path / "Reprint.app/Contents/Frameworks/static"
    link.parent.mkdir()
    link.symlink_to(resources, target_is_directory=True)
    monkeypatch.setattr(jobs, "SAMPLE", link / sample.name)
    monkeypatch.setattr(jobs.Path, "home", lambda: tmp_path)
    assert jobs.config()["sample"] == str(sample.resolve())
    manager = jobs.JobManager()
    destinations = []
    monkeypatch.setattr(manager, "run", lambda path, parent, *args: destinations.append(parent))
    for path in (jobs.SAMPLE, sample, tmp_path / "clips/sample.mp4"):
        manager.start(dict(path=str(path), output=""))
        manager.worker.join()
    assert destinations == [tmp_path / "Movies", tmp_path / "Movies", (tmp_path / "clips").resolve()]


def test_drop_destination(tmp_path, monkeypatch):
    manager = jobs.JobManager()
    destinations = []
    monkeypatch.setattr(jobs.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(manager, "run", lambda path, parent, *args: destinations.append(parent))
    data = dict(path=str(tmp_path / "cache" / "Video.mov"), drop_id="abc")
    manager.start(data)
    manager.worker.join()
    manager.start(dict(data, output=str(tmp_path / "Prints")))
    manager.worker.join()
    assert destinations == [tmp_path / ("Videos" if sys.platform == "win32" else "Movies"), tmp_path / "Prints"]


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg required")
@pytest.mark.parametrize("mode,fmt", [("16mm", "pdf"), ("35mm", "pdf"), ("grid", "tiff")])
def test_export(tmp_path, mode, fmt):
    manager = jobs.JobManager()
    manager.start(dict(path=str(jobs.SAMPLE), output=str(tmp_path), mode=mode, format=fmt,
                       step=30, keep=True, rows=1, dpi=144))
    manager.worker.join(timeout=30)
    result = manager.status()
    assert result["phase"] == "done", result
    assert result["total"] == result["count"] == 10
    assert "HL-L3210CW" in result["report"]
    folder, = tmp_path.iterdir()
    assert str(folder.resolve()) == result["folder"]
    frames = sorted((folder / "frames").glob("*.png"))
    assert len(frames) == 10
    if fmt == "pdf":
        pdf = PdfReader(folder / "sheets.pdf")
        assert len(pdf.pages) == 1
        with Image.open(frames[-1]) as last:
            assert pdf.pages[0]["/Resources"]["/XObject"]["/I0"].get_data() == last.tobytes()
    else:
        assert len(list(folder.glob("*.tif"))) == 3
        with Image.open(folder / "page-0001.tif") as page:
            assert page.info["dpi"] == (144, 144)


def test_cancel_and_concurrent_start(tmp_path, monkeypatch):
    entered = Event()
    manager = jobs.JobManager()

    def extract(path, folder, step, progress, cancelled):
        (folder / "temp.png").touch()
        entered.set()
        assert manager.stop.wait(5)
        raise InterruptedError

    monkeypatch.setattr(jobs.video, "probe", lambda p: {"frames": 100})
    monkeypatch.setattr(jobs.video, "extract", extract)
    args = dict(path=str(jobs.SAMPLE), output=str(tmp_path), keep=True)
    manager.start(args)
    assert entered.wait(5)
    with pytest.raises(RuntimeError, match="Another export"):
        manager.start(args)
    manager.shutdown()
    assert manager.status()["phase"] == "cancelled"
    assert not list(tmp_path.iterdir())


def test_export_actions_are_bound_to_displayed_job(tmp_path, monkeypatch):
    manager = jobs.JobManager()
    args = dict(path=str(jobs.SAMPLE), output=str(tmp_path))
    entered = Event()
    opened = []
    monkeypatch.setattr(jobs.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(jobs.subprocess, "Popen", lambda cmd: opened.append(jobs.Path(cmd[-1])))

    def complete(*args):
        manager.update(phase="done", folder=str(tmp_path))

    def wait_for_cancel(*args):
        entered.set()
        manager.stop.wait(5)
        manager.update(phase="cancelled")

    monkeypatch.setattr(manager, "run", complete)
    previous = manager.start(args)["job_id"]
    manager.worker.join()
    current = manager.start(args)["job_id"]
    manager.worker.join()
    assert previous != current == manager.status()["job_id"]
    with pytest.raises(RuntimeError, match="no longer current"):
        manager.reveal(previous)
    with pytest.raises(ValueError, match="Missing export ID"):
        manager.reveal(None)
    assert not opened
    manager.reveal(current)
    assert opened == [tmp_path]

    monkeypatch.setattr(manager, "run", wait_for_cancel)
    running = manager.start(args)["job_id"]
    assert entered.wait(5)
    with pytest.raises(RuntimeError, match="no longer current"):
        manager.cancel(current)
    with pytest.raises(ValueError, match="Missing export ID"):
        manager.cancel(None)
    assert not manager.stop.is_set()
    manager.cancel(running)
    assert manager.stop.is_set()
    manager.worker.join(timeout=5)
    assert manager.status()["phase"] == "cancelled"


def test_bad_path_and_layout(tmp_path):
    manager = jobs.JobManager()
    args = dict(path=str(tmp_path / "missing.mov"), output=str(tmp_path))
    with pytest.raises(ValueError, match="Step"):
        manager.start(dict(args, step=0))
    with pytest.raises(ValueError, match="too large"):
        manager.start(dict(args, mode="grid", page_width=1440, page_height=1440,
                           format="tiff", dpi=1200))
    manager.start(args)
    manager.worker.join(timeout=5)
    assert manager.status()["phase"] == "error"
    assert "missing.mov" in manager.status()["error"]
    assert not list(tmp_path.iterdir())
