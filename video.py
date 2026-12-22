"""Local video inspection and lossless frame separation via FFmpeg."""

import base64
from collections.abc import Callable
from fractions import Fraction
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

# Restrict both programs to local, self-contained media, excluding playlists,
# image sequence patterns and network protocols. V excludes cover art.
_INPUT = ["-v", "error", "-protocol_whitelist", "file", "-format_whitelist",
          "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mxf,mpeg,mpegts,asf,flv,ogg,dv"]
_MIN_FREE = 1024 ** 3
_THUMBNAILS = 10
_STRIP_SCAN_LIMIT = 600


def tool_path(name: str) -> str | None:
    """Bundled apps must never pick another executable from the launch directory or PATH."""
    if hasattr(sys, "_MEIPASS"):
        path = Path(sys._MEIPASS, "tools", name + (".exe" if sys.platform == "win32" else ""))
        return str(path) if path.is_file() else None
    return shutil.which(name)


def _tool(name):
    path = tool_path(name)
    if not path:
        raise ValueError(f"Could not find {name}. Reinstall Reprint or install FFmpeg.")
    return path


def _creation_flags():
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _source(path: Path) -> Path:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Choose a local video file: {path}")
    return path


def _error(path, stderr):
    # FFmpeg often repeats a long temporary path after the actual diagnostic.
    lines = stderr.decode(errors="replace").replace(f"{path}: ", "").strip().splitlines()
    detail = re.sub(r"^\[.*?\] ", "", lines[-1])[:240] if lines else "No video frames found"
    return ValueError(f"Cannot decode {path.name}: {detail}")


def _run(path, program, args, cwd=None):
    try:
        result = subprocess.run([_tool(program), *_INPUT, *args], capture_output=True,
                                cwd=cwd, stdin=subprocess.DEVNULL, timeout=15,
                                creationflags=_creation_flags())
    except FileNotFoundError as exc:
        raise ValueError(f"Install FFmpeg to use {program}.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{program} timed out reading {path.name}.") from exc
    if result.returncode:
        raise _error(path, result.stderr)
    return result.stdout


@lru_cache(maxsize=32)
def _streams(path, identity):
    raw = _run(path, "ffprobe", [
        "-select_streams", "V:0", "-show_entries",
        "stream=width,height,sample_aspect_ratio,pix_fmt,codec_name,avg_frame_rate,r_frame_rate,duration,nb_frames,"
        "start_pts,time_base,duration_ts:stream_side_data=rotation:format=duration,start_time,format_name",
        "-of", "json", "-i", path,
    ])
    info = json.loads(raw)
    if not info.get("streams"):
        raise ValueError(f"No video stream found in {path.name}.")
    return info["streams"][0], info.get("format", {})


def _identity(path):
    # Invalidate metadata and timing checks if the file is replaced.
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def _metadata(path):
    stream, container = _streams(path, _identity(path))
    width, height = stream["width"], stream["height"]
    # FFmpeg auto-rotates the decoded pixels. A quarter turn also inverts
    # the pixel aspect, so rotate the display ratio along with the raster.
    try:
        sar = Fraction(stream.get("sample_aspect_ratio", "1:1").replace(":", "/"))
    except (ValueError, ZeroDivisionError):
        sar = 1
    aspect = width * (sar if sar > 0 else 1) / height
    for side in stream.get("side_data_list", []):
        if side.get("rotation", 0) % 180 == 90:
            width, height = height, width
            aspect = 1 / aspect
            break
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            fps = float(Fraction(stream[key]))
        except (KeyError, ZeroDivisionError, ValueError):
            continue
        if fps > 0:
            break
    duration = float(stream.get("duration") or container.get("duration") or 0)
    count = int(stream.get("nb_frames", 0))
    if not math.isfinite(duration) or duration <= 0:
        duration = count / fps if fps else 0.0
    return dict(width=width, height=height, display_aspect=float(aspect),
                codec=stream.get("codec_name", "unknown"), pix_fmt=stream.get("pix_fmt", ""),
                fps=fps, duration=duration, frames=count or round(fps * duration),
                estimated=not count)


@lru_cache(maxsize=32)
def _seek_rate(path, identity):
    """Check the presentation timestamps once, without decoding any pixels."""
    stream, container = _streams(path, identity)
    try:
        count = int(stream["nb_frames"])
        rate = Fraction(stream["avg_frame_rate"])
        ticks = 1 / (rate * Fraction(stream["time_base"]))
        if ("mov" not in container["format_name"].split(",") or stream["start_pts"] != 0
                or float(container["start_time"]) != 0 or rate != Fraction(stream["r_frame_rate"])
                or ticks <= 0 or ticks.denominator != 1 or not 0 < count <= 1_000_000
                or int(stream["duration_ts"]) != count * ticks):
            return 0
        # Matching rates alone cannot rule out irregular timestamps halfway
        # through a clip. B-frames can arrive out of presentation order.
        raw = _run(path, "ffprobe", [
            "-select_streams", "V:0", "-show_entries", "packet=pts", "-of", "csv=p=0",
            "-read_intervals", f"%+#{count + 1}", "-i", path,
        ])
        seen = bytearray(count)
        for line in raw.splitlines():
            index, remainder = divmod(int(line), ticks.numerator)
            if remainder or not 0 <= index < count or seen[index]:
                return 0
            seen[index] = 1
        return float(rate) if all(seen) else 0
    except (KeyError, ValueError, ZeroDivisionError):
        return 0


def _selection(path, first, step):
    if type(step) is not int or step < 1:
        raise ValueError("Frame step must be a positive integer.")
    if type(first) is not int or first < 1:
        raise ValueError("First frame must be a positive integer.")
    offset = first - 1
    rate = _seek_rate(path, _identity(path)) if offset else 0
    # Aim just before the requested PTS to avoid rounding past a
    # fractional boundary when FFmpeg converts -ss to microseconds.
    seconds = (offset - 0.25) / rate if rate else 0
    filters = []
    if offset and not seconds:
        filters.append(f"trim=start_frame={offset}")
    if step > 1:
        filters.append(f"select='not(mod(n,{step}))'")
    return seconds, filters


def _thumbs(path, seconds=0, count=1, *, filters=(), large=False):
    seek = ["-ss", f"{seconds:.6f}"] if seconds else []
    info = _metadata(path)
    aspect = info["display_aspect"]
    w, h = (min(1440, info["width"]), min(1080, info["height"])) if large else (240, 160)
    width = max(1, round(min(w, h * aspect)))
    height = max(1, round(min(h, w / aspect)))
    chain = list(filters)
    # Only alpha-capable formats need a paper layer. Derive it from the
    # selected frames so seeks, variable timestamps and durations match.
    if info["pix_fmt"].startswith(("rgba", "argb", "bgra", "abgr", "yuva", "gbrap",
                                   "ya", "ayuv", "vuya", "uyva", "pal8")):
        chain.append("format=rgba,split[bg][fg];[bg]lutrgb=r=255:g=255:b=255:a=255[white];"
                     "[white][fg]overlay=format=rgb:alpha=straight")
    chain.extend([f"scale={width}:{height}", "setsar=1", "format=yuvj444p"])
    with TemporaryDirectory() as temp:
        _run(path, "ffmpeg", [
            "-nostdin", *seek, "-i", path, "-map", "0:V:0", "-frames:v", str(count),
            "-fps_mode", "passthrough", "-vf", ",".join(chain),
            "-q:v", "2" if large else "3", "thumb-%04d.jpg",
        ], cwd=temp)
        return ["data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()
                for p in sorted(Path(temp).glob("thumb-*.jpg"))]


def probe(path: Path) -> dict:
    source = _source(path)
    info = _metadata(source)
    images = _thumbs(source)
    if not images:
        raise _error(source, b"")
    return dict(info, thumbnail=images[0])


def preview(path: Path, info=None, *, limit=10) -> list[str]:
    """Decode short sequences in full, or seek to representative frames."""
    source = _source(path)
    info = info or _metadata(source)
    duration = info["duration"]
    if not duration or 0 < info["frames"] <= limit:
        return _thumbs(source, count=limit)
    # For short clips, ten separate seeks can decode the same keyframe
    # interval repeatedly. Sample the strip in one bounded sequential pass.
    if _THUMBNAILS <= info["frames"] <= _STRIP_SCAN_LIMIT and not info.get("estimated"):
        indices = [i * info["frames"] // _THUMBNAILS for i in range(_THUMBNAILS)]
        match = "+".join(f"eq(n,{index})" for index in indices)
        return _thumbs(source, count=_THUMBNAILS, filters=[f"select='{match}'"])
    # Input-side seeks avoid decoding a whole feature just to preview it.
    images = [info["thumbnail"]] if info.get("thumbnail") else []
    for i in range(len(images), _THUMBNAILS):
        images.extend(_thumbs(source, seconds=duration * i / _THUMBNAILS))
    return images


def preview_range(path: Path, first: int, count: int, step: int = 1, *, large=False) -> list[str]:
    """Return a sheet's thumbnails in source order, or one inspector image."""
    if type(count) is not int or not 1 <= count <= (1 if large else 300):
        raise ValueError("Request one inspector image or 1–300 thumbnails.")
    source = _source(path)
    seconds, filters = _selection(source, first, step)
    return _thumbs(source, seconds, count, filters=filters, large=large)


def extract(path: Path, directory: Path, step: int, progress: Callable[[int], None],
            cancelled: Callable[[], bool], *, first=1, last=None, scale=None,
            originals: Path | None = None) -> list[Path]:
    """Separate every Nth frame starting at first. Both bounds are one-based and inclusive."""
    source = _source(path)
    if last is not None and (type(last) is not int or type(first) is not int or last < first):
        raise ValueError("Last frame must be at or after the first frame.")
    if scale is not None and (not isinstance(scale, tuple) or len(scale) != 2
                              or any(type(d) is not int or d < 1 for d in scale)):
        raise ValueError("Scale needs a positive integer width and height.")
    if originals is not None and (not scale or originals.resolve() == directory.resolve()):
        raise ValueError("Keeping originals requires a print size and a separate folder.")
    destinations = (directory, originals) if originals is not None else (directory,)
    for folder in destinations:
        if not folder.is_dir() or any(folder.iterdir()):
            raise ValueError(f"Choose an empty frame directory: {folder}")

    def check_job():
        if cancelled():
            raise InterruptedError("Frame extraction cancelled.")
        for folder in destinations:
            if shutil.disk_usage(folder).free < _MIN_FREE:
                raise ValueError(f"Less than 1 GiB free on the volume containing {folder}.")

    check_job()
    seconds, filters = _selection(source, first, step)
    seek = ["-ss", f"{seconds:.6f}"] if seconds else []
    limit = ["-frames:v", str((last - first) // step + 1)] if last is not None else []
    png = [*limit, "-fps_mode", "passthrough", "-compression_level", "2"]
    pattern = "frame_%010d.png"
    resize = f"scale={scale[0]}:{scale[1]}:flags=lanczos" if scale else None
    if originals is not None:
        # Select once before splitting. Escape directory '%' characters for
        # FFmpeg's image2 sequence formatter in the second output path.
        split = ",".join([*filters, "split=2[full][copy]"])
        graph = f"[0:V:0]{split};[copy]{resize}[print]"
        full = str(originals.resolve()).replace("%", "%%") + "/" + pattern
        outputs = ["-filter_complex", graph, "-map", "[print]", *png, pattern,
                   "-map", "[full]", *png, full]
    else:
        if resize:
            filters.append(resize)
        select = ["-vf", ",".join(filters)] if filters else []
        outputs = ["-map", "0:V:0", *select, *png, pattern]
    command = [_tool("ffmpeg"), *_INPUT, "-nostdin", "-n", "-xerror",
               "-stats_period", "0.2", "-progress", "pipe:1",
               *seek, "-i", source, *outputs]
    try:
        proc = subprocess.Popen(command, cwd=directory, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=_creation_flags())
    except FileNotFoundError as exc:
        raise ValueError("Install FFmpeg to separate video frames.") from exc

    reported = 0
    try:
        while True:
            try:
                _, stderr = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired as waiting:
                check_job()
                # communicate() preserves output across timeouts. Inspect only
                # the latest complete report, even for very long exports.
                counts = re.findall(rb"^frame=(\d+)\r?\n", (waiting.stdout or b"")[-1024:], re.M)
                count = int(counts[-1]) if counts else reported
                # On Windows communicate() buffers stdout until the process exits.
                if sys.platform == "win32" and not counts:
                    while (directory / (pattern % (count + 1))).is_file():
                        count += 1
                if count > reported:
                    reported = count
                    progress(reported)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
    check_job()
    if proc.returncode:
        raise _error(source, stderr)
    frames = sorted(directory.glob("frame_*.png"))
    if not frames:
        raise _error(source, b"")
    if originals is not None and any(not (originals / frame.name).is_file() for frame in frames):
        raise ValueError("Missing full-resolution frame during print optimization.")
    if len(frames) != reported:
        progress(len(frames))
    return frames
