"""End-to-end FFmpeg checks with tiny videos built locally."""

import base64
import io
from pathlib import Path
import shutil
import subprocess
from unittest.mock import Mock

import pytest
from PIL import Image
from pypdf import PdfReader

import jobs
import video


pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                reason="requires FFmpeg and ffprobe")


def make_clip(folder, *, count=6, variable=False):
    for i in range(count):
        Image.new("RGB", (80, 40), (i * 10, 50, 20)).save(folder / f"{i}.png")
    path = folder / "reel 100% $(1).mov"
    select = ["-vf", "select='not(eq(n,2)+eq(n,4))'"] if variable else []
    subprocess.run(["ffmpeg", "-v", "error", "-framerate", "3", "-i", "%d.png",
                    *select, "-c:v", "png", "-fps_mode", "passthrough", path.name],
                   cwd=folder, check=True)
    return path


def thumb(url):
    header, encoded = url.split(",")
    assert header == "data:image/jpeg;base64"
    return Image.open(io.BytesIO(base64.b64decode(encoded)))


def single_frame(folder, image, sar="1/1"):
    image.save(folder / "source.png")
    path = folder / "source.mov"
    subprocess.run(["ffmpeg", "-v", "error", "-i", "source.png", "-vf", f"setsar={sar}",
                    "-c:v", "png", path.name], cwd=folder, check=True)
    return path


def test_transparent_video_previews_on_white(tmp_path):
    image = Image.new("RGBA", (120, 80), (255, 0, 0, 0))
    image.paste((255, 0, 0, 128), (40, 0, 80, 80))
    image.paste((0, 0, 255, 255), (80, 0, 120, 80))
    clip = single_frame(tmp_path, image)
    for url in (video.probe(clip)["thumbnail"], video.preview(clip)[0],
                video.preview_range(clip, 1, 1)[0], video.preview_range(clip, 1, 1, large=True)[0]):
        with thumb(url) as preview:
            for i, expected in enumerate(((255, 255, 255), (255, 127, 127), (0, 0, 255))):
                pixel = preview.getpixel((round((i + 0.5) * preview.width / 3), preview.height // 2))
                assert pixel == pytest.approx(expected, abs=4)


def test_rotated_anamorphic_preview(tmp_path):
    source = single_frame(tmp_path, Image.new("RGB", (720, 480)), "32/27")
    rotated = tmp_path / "rotated.mov"
    result = subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", source,
                             "-c", "copy", rotated], capture_output=True, text=True)
    if "Unrecognized option" in result.stderr:
        pytest.skip("This FFmpeg cannot create a video rotation tag.")
    assert result.returncode == 0, result.stderr
    info = video.probe(rotated)
    assert info["display_aspect"] == pytest.approx(9 / 16)
    assert thumb(info["thumbnail"]).size == (90, 160)


@pytest.mark.parametrize("fit,fmt,optimize", [
    ("pad", "pdf", True), ("pad", "tiff", False),
    ("crop", "pdf", False), ("crop", "tiff", True),
])
def test_anamorphic_video_print(tmp_path, fit, fmt, optimize):
    image = Image.new("RGB", (720, 480), "red")
    image.paste("blue", (72, 0, 648, 480))
    clip = single_frame(tmp_path, image, "32/27")
    info = jobs.inspect_video({"path": str(clip)})
    assert (info["width"], info["height"]) == image.size
    assert info["display_aspect"] == pytest.approx(16 / 9)
    assert thumb(info["thumbs"][0]).size == (240, 135)
    assert thumb(video.preview_range(clip, 1, 1, large=True)[0]).size == (720, 405)

    manager = jobs.JobManager()
    manager.start(dict(path=str(clip), output=str(tmp_path), mode="16mm", format=fmt,
                       fit=fit, optimize=optimize, keep=True, dpi=288))
    manager.worker.join(timeout=30)
    result = manager.status()
    assert result["phase"] == "done", result
    folder = Path(result["folder"])
    with Image.open(next((folder / "frames").glob("*.png"))) as original:
        assert original.size == image.size
        assert original.tobytes() == image.tobytes()
    if optimize:
        assert ("246 × 139" if fit == "pad" else "321 × 181") in result["report"]
    if fmt == "pdf":
        pdf = folder / "sheets.pdf"
        embedded = PdfReader(pdf).pages[0]["/Resources"]["/XObject"]["/I0"]
        assert (embedded["/Width"], embedded["/Height"]) == ((246, 139) if optimize else image.size)
        subprocess.run(["pdftoppm", "-r", "288", pdf, folder / "proof"], check=True)
        proof = folder / "proof-1.ppm"
    else:
        proof = folder / "page-0001.tif"
    with Image.open(proof) as page:
        scale = page.width / 612
        # A 16:9 pad leaves 2.52 pt of paper at top. Crop removes 11.6%
        # from each side, so neither red edge should reach the sheet.
        top = page.getpixel((round(44.75 * scale), round(53.6 * scale)))
        left = page.getpixel((round(31 * scale), round(63 * scale)))
        assert top == pytest.approx((255, 255, 255) if fit == "pad" else (0, 0, 255), abs=3)
        assert left == pytest.approx((255, 0, 0) if fit == "pad" else (0, 0, 255), abs=3)


@pytest.mark.parametrize("count", [6, 20])
def test_inspect_and_sample(tmp_path, count):
    clip = make_clip(tmp_path, count=count)
    info = video.probe(clip)
    assert info["frames"] == count and not info["estimated"]
    assert info["codec"] == "png" and info["fps"] == 3
    assert info["duration"] == pytest.approx(count / 3)
    assert (info["width"], info["height"]) == (80, 40)
    thumbs = video.preview(clip)
    assert info["thumbnail"] == thumbs[0]
    assert thumb(thumbs[0]).size == (240, 120)
    reds = [thumb(t).getpixel((20, 20))[0] for t in thumbs]
    assert reds == pytest.approx(list(range(0, count * 10, 10 if count == 6 else 20)), abs=3)


def test_short_strip_one_pass(tmp_path, monkeypatch):
    clip = make_clip(tmp_path, count=21)
    info = video.probe(clip)
    run = Mock(wraps=video._run)
    monkeypatch.setattr(video, "_run", run)
    thumbs = video.preview(clip, info)
    assert run.call_count == 1
    assert len(thumbs) == 10
    assert [thumb(t).getpixel((20, 20))[0] for t in thumbs] == pytest.approx(range(0, 200, 20), abs=3)


@pytest.mark.parametrize("step,expected", [(1, [0, 10, 30, 50]), (2, [0, 30]), (99, [0])])
def test_sample_decoded_frames_instead_of_resampling_time(tmp_path, step, expected):
    clip = make_clip(tmp_path, variable=True)
    folder = tmp_path / "frames %05d"
    folder.mkdir()
    counts = []
    paths = video.extract(clip, folder, step, counts.append, lambda: False)
    assert counts[-1] == len(expected)
    assert paths == sorted(folder.glob("*.png"))
    assert [Image.open(f).getpixel((0, 0)) for f in paths] == [(v, 50, 20) for v in expected]


def test_invalid_inputs_and_cancel(tmp_path, monkeypatch):
    invalid = tmp_path / "bad.mov"
    invalid.write_bytes(b"not video")
    with pytest.raises(ValueError, match="bad.mov") as error:
        video.probe(invalid)
    assert str(tmp_path) not in str(error.value)
    with pytest.raises(ValueError, match="missing.mov"):
        video.probe(tmp_path / "missing.mov")
    folder = tmp_path / "frames"
    folder.mkdir()
    with pytest.raises(ValueError, match="positive integer"):
        video.extract(invalid, folder, 0, Mock(), lambda: False)
    with pytest.raises(InterruptedError):
        video.extract(invalid, folder, 1, Mock(), lambda: True)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: Mock(free=100))
    with pytest.raises(ValueError, match="1 GiB"):
        video.extract(invalid, folder, 1, Mock(), lambda: False)
    assert not list(folder.iterdir())


def test_cancel_running_extraction_reaps_ffmpeg(tmp_path, monkeypatch):
    path = tmp_path / "clip.mov"
    path.touch()
    folder = tmp_path / "frames"
    folder.mkdir()
    proc = Mock()
    proc.communicate.side_effect = [subprocess.TimeoutExpired("ffmpeg", 0.2), (b"", b"")]
    proc.poll.return_value = None
    monkeypatch.setattr(subprocess, "Popen", Mock(return_value=proc))
    with pytest.raises(InterruptedError):
        video.extract(path, folder, 1, Mock(), Mock(side_effect=[False, True]))
    proc.kill.assert_called_once()
    assert proc.communicate.call_count == 2


def test_rotation_applies_to_probe_and_separated_frames(tmp_path):
    path = make_clip(tmp_path)
    rotated = tmp_path / "rotated.mov"
    result = subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", path,
                             "-c", "copy", rotated], capture_output=True, text=True)
    if "Unrecognized option" in result.stderr:
        pytest.skip("This FFmpeg cannot create a video rotation tag.")
    assert result.returncode == 0, result.stderr
    info = video.probe(rotated)
    assert (info["width"], info["height"]) == (40, 80)
    assert thumb(info["thumbnail"]).size == (80, 160)
    folder = tmp_path / "frames"
    folder.mkdir()
    first = video.extract(rotated, folder, 1, Mock(), lambda: False)[0]
    with Image.open(first) as image:
        assert image.size == (40, 80)
    assert thumb(video.preview_range(rotated, 2, 1, large=True)[0]).size == (40, 80)


@pytest.mark.parametrize("variable,first,last,step,expected", [
    (False, 2, 5, 2, [10, 30]),
    (False, 3, None, 3, [20, 50]),
    (False, 6, 6, 1, [50]),
    (True, 2, 4, 2, [10, 50]),
    (True, 3, 3, 1, [30]),
])
def test_selected_range_matches_export(tmp_path, variable, first, last, step, expected):
    clip = make_clip(tmp_path, variable=variable)
    assert bool(video._selection(clip, first, step)[0]) == (not variable)
    images = video.preview_range(clip, first, len(expected), step)
    assert [thumb(im).getpixel((20, 20))[0] for im in images] == pytest.approx(expected, abs=3)
    folder = tmp_path / "export"
    folder.mkdir()
    counts = []
    files = video.extract(clip, folder, step, counts.append, lambda: False,
                          first=first, last=last, scale=(30, 15))
    assert counts[-1] == len(files) == len(expected)
    for path, red in zip(files, expected):
        with Image.open(path) as image:
            assert image.size == (30, 15)
            assert image.getpixel((0, 0)) == (red, 50, 20)


def test_fractional_rate_and_keyframe_seek(tmp_path):
    clip = tmp_path / "test.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=320x180:rate=30000/1001", "-frames:v", "100",
                    "-c:v", "mpeg4", "-bf", "2", "-g", "12", clip], check=True)
    reference = video.preview_range(clip, 1, 100)
    assert len(reference) == 100
    assert video._selection(clip, 61, 3)[0]
    assert video.preview_range(clip, 61, 20, 3) == reference[60::3]
    assert video.preview_range(clip, 101, 1) == []


def test_late_timestamp_jitter(tmp_path):
    # Both advertised frame rates can still be 30 despite this earlier PTS.
    clip = tmp_path / "jitter.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=160x120:rate=30", "-frames:v", "120",
                    "-vf", "settb=1/3000,setpts='PTS-40*eq(N,100)'",
                    "-fps_mode", "passthrough", "-enc_time_base", "1/3000",
                    "-c:v", "mpeg4", clip], check=True)
    reference = video.preview_range(clip, 1, 120)
    assert not video._selection(clip, 101, 1)[0]
    assert video.preview_range(clip, 101, 1) == [reference[100]]


def test_range_bounds(tmp_path):
    clip = make_clip(tmp_path)
    folder = tmp_path / "frames"
    folder.mkdir()
    for first, count, step, large in [(0, 1, 1, False), (1, 0, 1, False),
                                      (1, 301, 1, False), (1, 2, 1, True), (1, 1, -1, False)]:
        with pytest.raises(ValueError):
            video.preview_range(clip, first, count, step, large=large)
    for options in [dict(first=0), dict(first=3, last=2), dict(last=False),
                    dict(scale=(0, 10)), dict(scale=("bad", 10))]:
        with pytest.raises(ValueError):
            video.extract(clip, folder, 1, Mock(), lambda: False, **options)
    assert not list(folder.iterdir())


@pytest.mark.parametrize("variable", [False, True])
def test_keep_originals_in_single_pass(tmp_path, variable):
    source = make_clip(tmp_path, variable=variable)
    originals = tmp_path / "originals 100% %05d"
    printed = tmp_path / "print"
    originals.mkdir()
    printed.mkdir()
    frames = video.extract(source, printed, 2, Mock(), lambda: False,
                           first=2, last=4, scale=(30, 15), originals=originals)
    assert [p.name for p in sorted(originals.glob("*.png"))] == [p.name for p in frames]
    assert len(frames) == 2
    for path, red in zip(frames, (10, 50 if variable else 30)):
        with Image.open(path) as small, Image.open(originals / path.name) as full:
            assert full.size == (80, 40) and small.size == (30, 15)
            assert full.getpixel((3, 3)) == small.getpixel((3, 3)) == (red, 50, 20)
