"""Exercise the packaged server in isolation without opening browser windows."""

import json
from pathlib import Path
import tempfile
import time
from urllib.request import Request, urlopen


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
    assert call("inspect", {"path": path})["frames"] == 300
    thumbs = call("preview", dict(path=path, first=115, count=3, step=5))["thumbs"]
    assert len(thumbs) == 3 and thumbs[0].startswith("data:image/jpeg;")
    with tempfile.TemporaryDirectory() as folder:
        for fmt in ("pdf", "tiff"):
            call(
                "start",
                dict(
                    path=path,
                    output=folder,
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
            output = Path(status["folder"]) / (
                "sheets.pdf" if fmt == "pdf" else "page-0001.tif"
            )
            assert output.stat().st_size > 1000 and status["total"] == 3
            if fmt == "tiff":
                assert len(list((output.parent / "frames").glob("*.png"))) == 3
