"""Headlessly exercise the actual bundled UI, video tools and print pipeline."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import Request, ProxyHandler, build_opener

from PIL import Image


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check(url, log, activation_event):
    if getattr(sys, "frozen", False):
        import pystray
        import video

        root = Path(sys._MEIPASS)
        require(pystray.Icon.__module__ == "pystray._win32", "Native tray backend missing")
        with Image.open(root / "Reprint.ico") as icon:
            icon.load()
        for name in ("ffmpeg", "ffprobe"):
            exe = root / "tools" / f"{name}.exe"
            require(exe.is_file() and Path(video.tool_path(name)) == exe, f"Missing bundled {name}")
        event_name = rf"Local\Reprint.Smoke.{os.getpid()}"
        with activation_event(event_name) as wait:
            require(wait and wait() and not wait(), "Initial activation failed")
            with activation_event(event_name) as second:
                require(second is None and wait(), "Second launch did not wake first instance")
        print("Windows tray, icon, single-instance event and bundled media tools passed", file=log)

    client = build_opener(ProxyHandler({}))

    def call(route, data=None):
        request = Request(
            url + "api/" + route,
            None if data is None else json.dumps(data).encode(),
            {"X-Reprint": "1", "Content-Type": "application/json"},
        )
        with client.open(request, timeout=60) as response:
            return json.load(response)

    for asset, marker in [
        ("", b"/preview.js"),
        ("preview.js", b"openInspector"),
        ("templates/direct-anim-16mm_v3.pdf", b"%PDF-"),
        ("templates/direct-anim-35mm-4perf_v3.pdf", b"%PDF-"),
    ]:
        with client.open(url + asset, timeout=10) as response:
            body = response.read()
            require(marker in body, f"Missing web app asset {asset}")
            if asset.endswith(".pdf"):
                require(response.headers.get_content_type() == "application/pdf"
                        and body.rstrip().endswith(b"%%EOF"), f"Invalid template {asset}")
    config = call("config")
    require(not config["missing"], f"Missing tools: {config['missing']}")
    path = config["sample"]
    require(call("inspect", {"path": path})["frames"] == 300, "Could not read sample video")
    thumbs = call("preview", dict(path=path, first=115, count=3, step=5))["thumbs"]
    require(len(thumbs) == 3 and all(t.startswith("data:image/jpeg;") for t in thumbs),
            "Unexpected sample preview")
    print("HTTP UI, sample inspection and three preview frames passed", file=log)

    with TemporaryDirectory(prefix="Reprint smoke ") as folder:
        for fmt in ("pdf", "tiff"):
            call("start", dict(
                path=path, output=folder, mode="35mm" if fmt == "pdf" else "16mm",
                first=3, last=203, step=100, fit="crop", format=fmt,
                optimize=fmt == "tiff", keep=fmt == "tiff",
            ))
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                status = call("status")
                if status["phase"] in ("done", "error", "cancelled"):
                    break
                time.sleep(0.1)
            require(status["phase"] == "done" and status["total"] == 3, f"{fmt} failed: {status}")
            result = Path(status["folder"])
            if fmt == "pdf":
                pdf = (result / "sheets.pdf").read_bytes()
                require(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
                        and len(pdf) > 1000, "Invalid PDF")
            else:
                with Image.open(result / "page-0001.tif") as image:
                    require(image.size == (5100, 6600) and image.info["dpi"] == (600, 600),
                            "Invalid TIFF dimensions or DPI")
                    image.load()
                require(len(list((result / "frames").glob("*.png"))) == 3, "Missing original frames")
            print(f"{fmt.upper()} sample export passed", file=log)
