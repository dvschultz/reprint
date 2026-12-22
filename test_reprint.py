"""Output fidelity and failure paths that a printed border cannot verify."""

import subprocess
import sys
from pathlib import Path

import imagecodecs
import numpy as np
import pytest
from PIL import Image, ImageCms, ImageColor
from pypdf import PdfReader


def run(*args, success=True):
    result = subprocess.run(
        [sys.executable, Path(__file__).with_name("reprint.py"), *args],
        text=True, capture_output=True,
    )
    assert (result.returncode == 0) == success, result.stderr
    assert "Traceback" not in result.stderr
    return result.stderr


def test_native_images_profiles_and_numbering(tmp_path):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    image = Image.new("RGBA", (37, 21), (17, 50, 80, 123))
    image.save(tmp_path / "2.PNG", icc_profile=profile)
    image.convert("RGB").save(tmp_path / "10.jpg", icc_profile=profile)
    image.save(tmp_path / "11.tiff", icc_profile=profile)
    output = tmp_path / "out.pdf"
    run("grid", tmp_path, "-o", output, "--rows", "1", "--columns", "2",
        "--page-width", "400", "--page-height", "300", "--start-count", "19",
        "--left", "45", "--top", "60", "--item-width", "105.15", "--item-height", "80")
    pdf = PdfReader(output, strict=True)
    assert [p.extract_text().strip() for p in pdf.pages] == ["19", "20"]
    page = pdf.pages[0]
    assert list(page.mediabox) == [0, 0, 400, 300]
    contents = page.get_contents().get_data()
    assert b"/F 24 Tf 20 252.768 Td" in contents
    assert b"105.15 0 0 80 150.15 160 cm" in contents
    png = page["/Resources"]["/XObject"]["/I0"]
    jpeg = page["/Resources"]["/XObject"]["/I1"]
    tiff = pdf.pages[1]["/Resources"]["/XObject"]["/I0"]
    for obj in (png, jpeg, tiff):
        assert (obj["/Width"], obj["/Height"]) == image.size
        space, icc = obj["/ColorSpace"]
        assert space == "/ICCBased"
        assert icc.get_object().get_data() == profile
    assert jpeg.get_data() == (tmp_path / "10.jpg").read_bytes()
    for obj in (png, tiff):
        assert obj.get_data() == image.convert("RGB").tobytes()
        assert obj["/SMask"].get_data() == image.getchannel("A").tobytes()


@pytest.mark.parametrize("ext", ["png", "tiff"])
def test_native_16bit(tmp_path, ext):
    pixels = np.arange(16 * 20 * 3, dtype=np.uint16).reshape(16, 20, 3)
    encode = imagecodecs.png_encode if ext == "png" else imagecodecs.tiff_encode
    (tmp_path / f"frame.{ext}").write_bytes(encode(pixels))
    output = tmp_path / "out.pdf"
    run("grid", tmp_path, "-o", output)
    obj = PdfReader(output).pages[0]["/Resources"]["/XObject"]["/I0"]
    assert obj["/BitsPerComponent"] == 16
    assert obj.get_data() == pixels.astype(">u2").tobytes()


def test_tiff_transparency_and_dpi(tmp_path):
    Image.new("RGBA", (50, 50), (255, 0, 0, 128)).save(tmp_path / "a.png")
    dest = tmp_path / "sheets"
    run("grid", tmp_path, "-o", dest, "--format", "tiff", "--dpi", "144")
    with Image.open(dest / "page-0001.tif") as page:
        assert page.info["dpi"] == (144, 144)
        assert page.size == (1584, 1224)
        assert page.getpixel((0, 0)) == (255, 255, 255)
        assert page.getpixel((200, 100)) == (255, 127, 127)


@pytest.mark.parametrize("name", ["PAGE-0001.TIF", "Page-0025.Tif", "page-0001.tif"])
def test_existing_tiff_pages_are_protected(tmp_path, name):
    Image.new("RGB", (2, 2)).save(tmp_path / "a.png")
    dest = tmp_path / "sheets"
    dest.mkdir()
    existing = dest / name
    existing.write_bytes(b"original")
    error = run("grid", tmp_path, "-o", dest, "--format", "tiff", "--dpi", "72", success=False)
    assert "page-*.tif" in error
    assert list(dest.iterdir()) == [existing]
    assert existing.read_bytes() == b"original"


@pytest.mark.parametrize("links_supported", [True, False])
def test_tiff_page_created_during_render_is_preserved(tmp_path, monkeypatch, links_supported):
    import render
    from layout import DEFAULT_PRESET, PRESETS

    dest = tmp_path / "sheets"
    dest.mkdir()
    existing = dest / "page-0001.tif"

    def stage_page(layout, paths, index, dpi, output):
        output.write_bytes(b"new")
        existing.write_bytes(b"other job")

    def unsupported_link(self, target):
        raise OSError("Hard links unavailable")

    if not links_supported:
        monkeypatch.setattr(Path, "hardlink_to", unsupported_link)
    monkeypatch.setattr(render, "tiff_page", stage_page)
    with pytest.raises(FileExistsError):
        render.render(PRESETS[DEFAULT_PRESET], [tmp_path / "a.png"], dest, "tiff", 72)
    assert existing.read_bytes() == b"other job"


@pytest.mark.parametrize("fmt", ["pdf", "tiff"])
def test_pad_overlap(tmp_path, fmt):
    Image.new("RGB", (32, 32), "blue").save(tmp_path / "1.png")
    Image.new("RGB", (32, 32), "red").save(tmp_path / "2.png")
    output = tmp_path / "pad"
    error = run("16mm", tmp_path, "-o", output, "--fit", "pad", "--format", fmt)
    assert "overlap" in error
    if fmt == "pdf":
        subprocess.run(["pdftoppm", "-r", "600", output, tmp_path / "page"], check=True)
        path = tmp_path / "page-1.ppm"
    else:
        path = output / "page-0001.tif"
    with Image.open(path) as page:
        # Each square extends (29.5 - 21.6291) / 2 points above its cell.
        # The second frame covers the first in the overlap.
        for y, rgb in [(47, "white"), (49, "red"), (69, "red"), (71, "blue"),
                       (98, "blue"), (100, "white")]:
            assert page.getpixel((300, round(y * 600 / 72))) == ImageColor.getrgb(rgb)
    path.unlink()


@pytest.mark.parametrize("fmt", ["pdf", "tiff"])
def test_invalid_frames_do_not_leave_partial_jobs(tmp_path, fmt):
    (tmp_path / ".hidden.png").write_bytes(b"invalid")
    (tmp_path / "folder.png").mkdir()
    (tmp_path / "notes.txt").write_text("test")
    Image.new("RGB", (2, 2)).save(tmp_path / "skip.jpg")
    dest = tmp_path / "output"
    assert "No PNG" in run("16mm", tmp_path, "-o", dest, success=False)
    broken = tmp_path / "broken.png"
    Image.new("RGB", (32, 32)).save(broken)
    broken.write_bytes(broken.read_bytes()[:45])  # intact header, truncated pixel data
    args = ("grid", tmp_path, "-o", dest, "--format", fmt, "--rows", "1", "--columns", "1")
    Image.new("RGB", (2, 2)).save(tmp_path / "1.png")
    assert "broken.png" in run(*args, success=False)
    assert not dest.exists()
