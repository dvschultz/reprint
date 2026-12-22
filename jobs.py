"""Run a single local video export, independent of the browser connection."""

import io
import math
from dataclasses import fields, replace
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

from layout import DEFAULT_PRESET, FIT_OPTIONS, PRESETS, Layout, film16, film35
from printer import BrotherCheck
from render import render
import video

SAMPLE = Path(__file__).resolve().parent / "static" / "sample.mp4"


def config():
    def settings(layout):
        return {f.name: getattr(layout, f.name) for f in fields(Layout) if f.init}

    return {
        "layouts": {
            "regular": settings(film16(30, "regular", "stretch")),
            "super": settings(film16(30, "super", "stretch")),
            "4": settings(film35(4)), "3": settings(film35(3)),
            **{name: settings(layout) for name, layout in PRESETS.items()},
        },
        "presets": list(PRESETS), "default": DEFAULT_PRESET,
        "sample": str(SAMPLE.resolve()), "platform": sys.platform, "picker": sys.platform in ("darwin", "win32"),
        "missing": [tool for tool in ("ffmpeg", "ffprobe") if not video.tool_path(tool)],
    }


def local_path(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Enter a local path.")
    text = value.strip()
    if text[0] in ("'", '"'):
        if len(text) < 2 or text[-1] != text[0]:
            raise ValueError("Check the closing quote on the path.")
        text = text[1:-1]
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise ValueError("Use an absolute path or a path starting with ~/.")
    return path.resolve()


def inspect_video(data):
    path = local_path(data.get("path"))
    info = video.probe(path)
    first = info.pop("thumbnail")
    return {**info, "path": str(path), "thumbs": [first]}


def thumbnails(data):
    path = local_path(data.get("path"))
    kind = choice(data, "kind", ["page", "detail", "strip"])
    if kind == "strip":
        return {"thumbs": video.preview(path, limit=10)}
    first = integer(data, "first", 1, 2**31 - 1)
    count = integer(data, "count", 1, 1 if kind == "detail" else 300)
    step = integer(data, "step", 1, 10000)
    return {"thumbs": video.preview_range(path, first, count, step, large=kind == "detail")}


def print_size(layout, width, height):
    """Retain enough source pixels for the visible cell at 600 PPI."""
    w, h = layout.placed_size(width, height)
    return min(width, math.ceil(w * 600 / 72)), min(height, math.ceil(h * 600 / 72))


def choice(data, key, options):
    value = data.get(key, options[0])
    if value not in options:
        raise ValueError(f"Invalid {key}.")
    return value


def integer(data, key, default, maximum, minimum=1):
    value = data.get(key, default)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{key.replace('_', ' ').capitalize()} must be between {minimum} and {maximum}.")
    return value


def sheet(data):
    mode = choice(data, "mode", ["16mm", "35mm", "grid"])
    if mode == "16mm":
        return film16(integer(data, "rows", 30, 100), choice(data, "film", ["regular", "super"]),
                      choice(data, "fit", FIT_OPTIONS))
    if mode == "35mm":
        return film35(choice(data, "perf", [4, 3]), choice(data, "fit", FIT_OPTIONS))
    preset = data.get("preset", DEFAULT_PRESET)
    if not isinstance(preset, str) or preset not in PRESETS:
        raise ValueError("Unknown grid preset.")
    base = PRESETS[preset]
    sizes = {}
    for key in ("left", "top", "item_width", "item_height", "page_width", "page_height"):
        value = data.get(key, getattr(base, key))
        low = -1440 if key in ("left", "top") else 0.1
        if type(value) not in (int, float) or not low <= value <= 1440:
            raise ValueError(f"Check the grid {key.replace('_', ' ')} in points.")
        sizes[key] = value
    return replace(base, **sizes, rows=integer(data, "rows", base.rows, 100),
                   columns=integer(data, "columns", base.columns, 100),
                   start_count=integer(data, "start_count", 1, 999999, 0))


class JobManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.worker = None
        self.state = {"phase": "idle"}

    def status(self):
        with self.lock:
            state = self.state.copy()
            if state["phase"] in ("extracting", "rendering") and state["count"]:
                elapsed = time.monotonic() - self.phase_start
                state["seconds_left"] = max(0, round(elapsed * (state["total"] / state["count"] - 1)))
            return state

    def update(self, **values):
        with self.lock:
            if "phase" in values:
                self.phase_start = time.monotonic()
            self.state.update(values)

    def start(self, data):
        path = local_path(data.get("path"))
        videos = "Videos" if sys.platform == "win32" else "Movies"
        # PyInstaller links the static directory into the app's Frameworks folder.
        default = Path.home() / videos if path == SAMPLE.resolve() or data.get("drop_id") else path.parent
        parent = local_path(data["output"]) if data.get("output") else default
        if parent.exists() and not parent.is_dir():
            raise ValueError("The destination must be a folder.")
        layout = sheet(data)
        fmt = choice(data, "format", ["pdf", "tiff"])
        dpi = integer(data, "dpi", 600, 1200, 72)
        step = integer(data, "step", 1, 10000)
        first = integer(data, "first", 1, 2**31 - 1)
        if "last" in data:
            integer(data, "last", first, 2**31 - 1, first)
        if data.get("optimize"):
            dpi = 600
        if fmt == "tiff" and max(layout.page_width * layout.page_height,
                                 layout.item_width * layout.item_height) * (dpi / 72)**2 > 160_000_000:
            raise ValueError("This TIFF would be too large. Reduce the DPI or page dimensions.")
        for key in ("keep", "printer", "optimize"):
            if key in data and type(data[key]) is not bool:
                raise ValueError(f"Invalid {key}.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("Another export is running.")
            self.stop.clear()
            self.state = {
                "job_id": uuid4().hex, "phase": "reading", "name": path.name, "count": 0, "total": 0,
            }
            self.worker = threading.Thread(
                target=self.run, args=(path, parent, layout, fmt, dpi, step, data), name="export"
            )
            self.worker.start()
            return self.state.copy()

    def _require_job(self, job_id):
        # Hold self.lock from this check through the action or folder lookup.
        if not isinstance(job_id, str) or not job_id:
            raise ValueError("Missing export ID. Reload Reprint and try again.")
        if job_id != self.state.get("job_id"):
            raise RuntimeError("This export is no longer current. Reload to see the latest export.")

    def cancel(self, job_id):
        with self.lock:
            self._require_job(job_id)
            if self.worker and self.worker.is_alive():
                self.stop.set()
            return self.state.copy()

    def shutdown(self):
        with self.lock:
            self.stop.set()
            worker = self.worker
        if worker:
            worker.join()

    def reveal(self, job_id):
        with self.lock:
            self._require_job(job_id)
            if self.state["phase"] != "done":
                raise ValueError("No completed export.")
            folder = Path(self.state["folder"])
        if not folder.is_dir():
            raise ValueError("The export folder has moved.")
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
        return {}

    def run(self, path, parent, layout, fmt, dpi, step, data):
        try:
            info = video.probe(path)
            layout.video_aspect = info.get("display_aspect")
            first = data.get("first", 1)
            last = data.get("last")
            frames = info["frames"] or 0
            if frames and not info.get("estimated") and max(first, last or 0) > frames:
                raise ValueError(f"The selected range exceeds the video's {frames} frames.")
            total = max(0, math.ceil(((last or frames) - first + 1) / step))
            self.update(phase="extracting", total=total)
            parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=parent, prefix=".reprint-") as temp:
                work = Path(temp)
                result = work / "result"
                result.mkdir()
                sequence = (result if data.get("keep") else work) / "frames"
                sequence.mkdir()
                options = {}
                if first != 1 or last is not None:
                    options.update(first=first, last=last)
                scale = None
                if data.get("optimize"):
                    size = info["width"], info["height"]
                    target = print_size(layout, *size)
                    if target != size:
                        scale = target
                if scale:
                    options["scale"] = scale
                    if data.get("keep"):
                        options["originals"] = sequence
                        sequence = work / "print"
                        sequence.mkdir()
                paths = video.extract(path, sequence, step, lambda n: self.update(count=n),
                                      self.stop.is_set, **options)
                if not paths:
                    raise ValueError("No frames were decoded.")
                if last is not None and len(paths) != total:
                    raise ValueError("The selected range extends beyond the decoded video.")
                if layout.film:
                    paths.reverse()
                pages = math.ceil(len(paths) / layout.capacity)
                self.update(phase="rendering", count=0, total=len(paths), pages=pages)
                count = 0

                def on_frame():
                    nonlocal count
                    if self.stop.is_set():
                        raise InterruptedError
                    if count % 30 == 0 and shutil.disk_usage(work).free < 1024**3:
                        raise ValueError("Less than 1 GB free on the output disk. Export stopped.")
                    count += 1
                    self.update(count=count)

                layout.check_bounds()
                check = BrotherCheck(layout) if data.get("printer", True) else None
                output = result / "sheets.pdf" if fmt == "pdf" else result
                render(layout, paths, output, fmt, dpi, check, on_frame=on_frame, generated=True)
                notes = io.StringIO()
                if data.get("optimize"):
                    print("Brother 600 PPI • " + (f"Print frames reduced to {scale[0]} × {scale[1]} px."
                          if scale else "Original resolution retained."), file=notes)
                if layout._warned_bounds:
                    print("Some frame positions extend beyond the paper.", file=notes)
                if layout._warned_overlap:
                    print("Tall frames overlap in pad mode.", file=notes)
                if check:
                    check.report(dpi if fmt == "tiff" else None, file=notes)
                if self.stop.is_set():
                    raise InterruptedError
                folder = parent / f"{path.stem[:80]} - {data.get('mode', '16mm')} - {uuid4().hex[:8]}"
                result.rename(folder)
            self.update(phase="done", folder=str(folder), report=notes.getvalue(), format=fmt)
        except InterruptedError:
            self.update(phase="cancelled")
        except Exception as exc:
            self.update(phase="error", error=str(exc) or type(exc).__name__)
