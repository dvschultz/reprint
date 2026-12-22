"""Check source color, transparency and orientation in both printed formats."""

import subprocess

import imagecodecs
import numpy as np
import pytest
from PIL import Image, ImageCms
from pypdf import PdfReader

from test_reprint import run

pytestmark = pytest.mark.parametrize("fmt", ["pdf", "tiff"])


def check_print(folder, fmt, expected, tolerance=1):
    """Sample all four quadrants of the first grid cell at 72 DPI."""
    if fmt == "pdf":
        pdf = folder / "sheet.pdf"
        run("grid", folder, "-o", pdf)
        subprocess.run(["pdftoppm", "-r", "72", "-singlefile", pdf, folder / "sheet"], check=True)
        path = folder / "sheet.ppm"
    else:
        run("grid", folder, "-o", folder / "out", "--format", "tiff", "--dpi", "72")
        path = folder / "out/page-0001.tif"
    with Image.open(path) as page:
        actual = [page.getpixel((x, y)) for y in (50, 94) for x in (97, 175)]
    np.testing.assert_allclose(actual, expected, atol=tolerance, rtol=0)


def test_png_transparency_key_uses_all_16_bits(tmp_path, fmt):
    # Adjacent values round to the same displayed gray. Only one is transparent.
    pixels = np.full((24, 40), 32768, dtype=np.uint16)
    pixels[:, 20:] = 32769
    Image.fromarray(pixels).save(tmp_path / "key.png", transparency=32768)
    check_print(tmp_path, fmt, [(255, 255, 255), (128, 128, 128)] * 2)


def test_tiff_associated_alpha_applied_once(tmp_path, fmt):
    # Half-transparent (1, 0, 0.5) premultiplied with alpha 0.5.
    rgba = np.full((24, 40, 4), (32768, 0, 16384, 32768), dtype=np.uint16)
    (tmp_path / "alpha.tif").write_bytes(imagecodecs.tiff_encode(rgba, extrasample=1))
    check_print(tmp_path, fmt, [(255, 127, 191)] * 4, tolerance=2)


@pytest.mark.parametrize("tagged", [False, True])
def test_lab_tiff(tmp_path, fmt, tagged):
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB"))
    red = ImageCms.profileToProfile(Image.new("RGB", (40, 24), "red"),
                                    ImageCms.createProfile("sRGB"), lab, outputMode="LAB")
    red.save(tmp_path / "lab.tif", icc_profile=lab.tobytes() if tagged else None)
    check_print(tmp_path, fmt, [(255, 0, 0)] * 4, tolerance=8)
    if tagged and fmt == "pdf":
        page = PdfReader(tmp_path / "sheet.pdf").pages[0]
        space, profile = page["/Resources"]["/XObject"]["/I0"]["/ColorSpace"]
        assert space == "/ICCBased"
        assert profile.get_object().get_data() == lab.tobytes()


@pytest.mark.parametrize("orientation,corners", [
    (1, "ABCD"), (2, "BADC"), (3, "DCBA"), (4, "CDAB"),
    (5, "ACBD"), (6, "CADB"), (7, "DBCA"), (8, "BDAC"),
])
def test_oriented_16bit_tiff(tmp_path, fmt, orientation, corners):
    # Four different quadrants distinguish rotations from mirrored rotations.
    values = {"A": 0, "B": 85, "C": 170, "D": 255}
    pixels = np.array([[0, 85], [170, 255]], dtype=np.uint16) * 257
    image = Image.fromarray(pixels.repeat(12, axis=0).repeat(20, axis=1))
    image.save(tmp_path / "rotated.tif", tiffinfo={274: orientation})
    check_print(tmp_path, fmt, [(values[key],) * 3 for key in corners])


def test_jpeg_exif_rotation_preserves_original_bytes(tmp_path, fmt):
    path = tmp_path / "rotated.jpg"
    image = Image.new("RGB", (40, 24), "red")
    image.paste("blue", (0, 12, 40, 24))
    exif = Image.Exif()
    exif[274] = 6
    image.save(path, exif=exif, quality=100, subsampling=0)
    original = path.read_bytes()
    check_print(tmp_path, fmt, [(0, 0, 255), (255, 0, 0)] * 2, tolerance=4)
    if fmt == "pdf":
        page = PdfReader(tmp_path / "sheet.pdf").pages[0]
        assert page["/Resources"]["/XObject"]["/I0"].get_data() == original
