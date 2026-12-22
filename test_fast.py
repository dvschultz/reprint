"""The FFmpeg-only path must keep the slower renderer's pixels and geometry."""

import subprocess

import imagecodecs
import numpy as np
from PIL import Image, ImageCms, PngImagePlugin
from pypdf import PdfReader
import pytest

from layout import film35
from render import render


def first_image(pdf):
    return PdfReader(pdf, strict=True).pages[0]["/Resources"]["/XObject"]["/I0"]


@pytest.mark.parametrize("fmt", ["pdf", "tiff"])
def test_native_pixels_and_printed_crop(tmp_path, fmt, monkeypatch):
    path = tmp_path / "generated.png"
    pixels = np.random.default_rng(8).integers(0, 256, (157, 322, 3), dtype=np.uint8)
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.fromarray(pixels).save(path, icc_profile=profile)
    assert path.read_bytes().count(b"IDAT") > 1
    layout = film35(4, "crop")
    standard, fast = tmp_path / "standard", tmp_path / "fast"
    render(layout, [path], standard, fmt, 144)
    with monkeypatch.context() as patch:
        def unexpected(*args):
            pytest.fail("Unnecessary PNG decode")

        patch.setattr(PngImagePlugin.PngImageFile, "load", unexpected)
        if fmt == "pdf":
            patch.setattr(imagecodecs, "png_decode", unexpected)
        render(layout, [path], fast, fmt, 144, generated=True)

    if fmt == "pdf":
        obj = first_image(fast)
        assert "/DecodeParms" not in first_image(standard)
        assert obj["/DecodeParms"]["/Predictor"] == 15
        assert obj.get_data() == pixels.tobytes()
        assert obj["/ColorSpace"][1].get_object().get_data() == profile
        for pdf in [standard, fast]:
            subprocess.run(["pdftoppm", "-r", "144", "-singlefile", pdf, pdf], check=True)
        assert standard.with_suffix(".ppm").read_bytes() == fast.with_suffix(".ppm").read_bytes()
    else:
        with Image.open(standard / "page-0001.tif") as before, Image.open(fast / "page-0001.tif") as after:
            assert before.tobytes() == after.tobytes()


@pytest.mark.parametrize("kind", ["alpha", "color-key", "rgb16", "exif"])
def test_fallback(tmp_path, kind):
    path = tmp_path / "generated.png"
    image = Image.new("RGB", (32, 24), "blue")
    if kind == "alpha":
        image.putalpha(125)
        image.save(path)
    elif kind == "color-key":
        image.save(path, transparency=(0, 0, 255))
    elif kind == "rgb16":
        path.write_bytes(imagecodecs.png_encode(np.asarray(image).astype(np.uint16) * 257))
    else:
        exif = Image.Exif()
        exif[274] = 6
        image.save(path, exif=exif)
    layout = film35(4, "crop")
    standard, fast = tmp_path / "standard", tmp_path / "fast"
    render(layout, [path], standard, "pdf", 144)
    render(layout, [path], fast, "pdf", 144, generated=True)
    assert "/DecodeParms" not in first_image(fast)
    assert standard.read_bytes() == fast.read_bytes()


@pytest.mark.parametrize("damage", ["checksum", "truncated", "missing end", "invalid length", "extra data"])
def test_damage_preserves_existing_output(tmp_path, damage):
    path = tmp_path / "generated.png"
    Image.new("RGB", (32, 24), "red").save(path)
    buf = bytearray(path.read_bytes())
    start = buf.index(b"IDAT")
    if damage == "checksum":
        buf[start + 8] ^= 1
    elif damage == "truncated":
        del buf[start + 12:]
    elif damage == "missing end":
        del buf[-12:]
    elif damage == "invalid length":
        buf[start - 4:start] = b"\x7f\xff\xff\xff"
    else:
        buf.extend(b"trailing bytes")
    path.write_bytes(buf)
    output = tmp_path / "print.pdf"
    output.write_bytes(b"unchanged")
    with pytest.raises(ValueError, match="generated.png"):
        render(film35(4), [path], output, "pdf", 600, generated=True)
    assert output.read_bytes() == b"unchanged"
