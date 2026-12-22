"""Integration between trim, preview, print optimization and saved presets."""

from pathlib import Path
import shutil

from PIL import Image
from pypdf import PdfReader
import pytest

import jobs
import presets


def test_presets_survive_reload_without_files(tmp_path, monkeypatch):
    monkeypatch.setattr(presets, "FILE", tmp_path / "mac" / "presets.json")
    settings = dict(mode="35mm", fit="crop", perf=3, step=6, optimize=True, format="pdf")
    payload = dict(name="Daily 35", settings={**settings, "path": "/private/movie.mov",
                                              "drop_id": "temporary", "output": "destination",
                                              "first": 21, "last": 105})
    presets.change(payload)
    assert presets.load() == {"Daily 35": settings}
    with pytest.raises(ValueError, match="already saved"):
        presets.change(payload)
    with pytest.raises(ValueError, match="Invalid fit"):
        presets.change(dict(name="broken", settings=dict(mode="16mm", fit="fill")))
    assert presets.change(dict(name="Daily 35", delete=True)) == {}
    assert presets.load() == {}


@pytest.mark.parametrize("fit,expected", [
    ("crop", (321, 181)), ("stretch", (246, 181)), ("pad", (246, 139)),
])
def test_brother_dimensions(fit, expected):
    sheet = jobs.sheet(dict(mode="16mm", fit=fit))
    assert jobs.print_size(sheet, 1920, 1080) == expected
    assert jobs.print_size(sheet, 120, 64) == (120, 64)


def test_limits(tmp_path):
    manager = jobs.JobManager()
    path = str(tmp_path / "fake.mov")
    for invalid in [dict(first=0), dict(first=9, last=7), dict(optimize="yes")]:
        with pytest.raises(ValueError):
            manager.start(dict(path=path, **invalid))
    for invalid in [dict(kind="detail", count=2), dict(count=301), dict(first=-4)]:
        with pytest.raises(ValueError):
            jobs.thumbnails(dict(path=path, **invalid))


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg required")
def test_trim_and_optimized_export(tmp_path):
    path = str(jobs.SAMPLE)
    info = jobs.inspect_video(dict(path=path))
    assert len(info["thumbs"]) == 1
    batch = jobs.thumbnails(dict(path=path, first=101, count=3, step=12))
    assert len(batch["thumbs"]) == 3
    assert jobs.thumbnails(dict(path=path, first=125))["thumbs"][0] == batch["thumbs"][2]
    manager = jobs.JobManager()
    manager.start(dict(path=path, output=str(tmp_path), mode="16mm", fit="crop", keep=True,
                       first=101, last=126, step=12, optimize=True))
    manager.worker.join(timeout=45)
    state = manager.status()
    assert state["phase"] == "done", state
    assert state["total"] == 3
    folder = Path(state["folder"])
    paths = list((folder / "frames").glob("*.png"))
    assert len(paths) == 3
    for png in paths:
        with Image.open(png) as image:
            assert image.size == (480, 270)
    page = PdfReader(folder / "sheets.pdf").pages[0]
    images = page["/Resources"]["/XObject"]
    assert len(images) == 3
    image = images["/I0"]
    assert image["/Width"] == 321 and image["/Height"] == 181
    assert image["/DecodeParms"]["/Predictor"] == 15
