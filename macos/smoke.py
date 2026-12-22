"""Exercise the packaged server in isolation without opening browser windows."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.request import Request, urlopen


@contextmanager
def temporary_home():
    """Exercise blank Save to without touching the artist's Movies directory."""
    with tempfile.TemporaryDirectory() as folder:
        home = os.environ.get("HOME")
        os.environ["HOME"] = folder
        try:
            yield Path(folder)
        finally:
            if home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = home


def check(url):
    def call(route, data=None):
        request = Request(
            url + "api/" + route,
            None if data is None else json.dumps(data).encode(),
            {"X-Reprint": "1", "Content-Type": "application/json"},
        )
        with urlopen(request, timeout=30) as response:
            return json.load(response)

    with urlopen(url, timeout=5) as response:
        assert b"/preview.js" in response.read()
    with urlopen(url + "preview.js", timeout=5) as response:
        assert b"openInspector" in response.read()
    for name in ("direct-anim-16mm_v3.pdf", "direct-anim-35mm-4perf_v3.pdf"):
        with urlopen(url + "templates/" + name, timeout=5) as response:
            assert response.headers.get_content_type() == "application/pdf", name
            pdf = response.read()
            assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), name
    config = call("config")
    assert not config["missing"]
    path = config["sample"]
    sample = call("inspect", {"path": path})
    assert sample["frames"] == 300 and sample["path"] == path
    thumbs = call("preview", dict(path=path, first=115, count=3, step=5))["thumbs"]
    assert len(thumbs) == 3 and thumbs[0].startswith("data:image/jpeg;")
    with temporary_home() as folder:
        for fmt in ("pdf", "tiff"):
            call(
                "start",
                dict(
                    path=path,
                    output="" if fmt == "pdf" else str(folder),
                    mode="35mm" if fmt == "pdf" else "16mm",
                    fit="crop",
                    format=fmt,
                    dpi=144,
                    step=100,
                    first=3,
                    last=203,
                    optimize=fmt == "tiff",
                    keep=fmt == "tiff",
                ),
            )
            for _ in range(300):
                status = call("status")
                if status["phase"] in ("done", "error", "cancelled"):
                    break
                time.sleep(0.1)
            assert status["phase"] == "done", status
            expected = folder / "Movies" if fmt == "pdf" else folder
            assert Path(status["folder"]).parent.resolve() == expected.resolve(), status
            output = Path(status["folder"]) / (
                "sheets.pdf" if fmt == "pdf" else "page-0001.tif"
            )
            assert output.stat().st_size > 1000 and status["total"] == 3
            if fmt == "tiff":
                assert len(list((output.parent / "frames").glob("*.png"))) == 3
