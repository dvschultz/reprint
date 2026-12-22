"""Check film fitting on the printed sheet, including the vertical flip."""

import subprocess

import numpy as np
from PIL import Image
from pypdf import PdfReader
import pytest

from test_reprint import run


@pytest.mark.parametrize("fmt", ["pdf", "tiff"])
@pytest.mark.parametrize("command, x, y, width, height", [
    ("16mm --fit crop", 30, 52, 29.5, 21.6291),
    ("16mm --film super --fit crop", 30, 52, 37.5, 21.6291),
    ("35mm --perf 4 --fit crop", 60, 50, 71.2, 53.7),
    ("35mm --perf 3 --fit crop", 60, 50, 71.2, 40.2938),
    ("35mm --perf 4 --fit pad", 60, 50, 71.2, 53.7),
    ("35mm --perf 3 --fit pad", 60, 50, 71.2, 40.2938),
])
def test_film_fit(tmp_path, fmt, command, x, y, width, height):
    # Red and green encode source x and y so we can locate the visible region.
    sources = [(480, 120)]
    if "crop" in command:
        sources.append((120, 480))
    for index, (w, h) in enumerate(sources):
        rgb = np.zeros((h, w, 3), dtype=np.uint8)
        rgb[:, :, 0] = np.linspace(0, 255, w)
        rgb[:, :, 1] = np.linspace(0, 255, h)[:, None]
        Image.fromarray(rgb).save(tmp_path / f"{2 - index}.png")

    output = tmp_path / "print"
    log = run(*command.split(), tmp_path, "-o", output, "--format", fmt, "--dpi", "288")
    assert "overlap" not in log
    if fmt == "pdf":
        images = PdfReader(output, strict=True).pages[0]["/Resources"]["/XObject"]
        for index, size in enumerate(sources):
            image = images[f"/I{index}"]
            assert (image["/Width"], image["/Height"]) == size
        subprocess.run(["pdftoppm", "-r", "288", output, tmp_path / "sheet"], check=True)
        path = tmp_path / "sheet-1.ppm"
    else:
        path = output / "page-0001.tif"

    with Image.open(path) as page:
        def pixel(x, y):
            return page.getpixel((round(x * 4), round(y * 4)))

        for index, (w, h) in enumerate(sources):
            cx, cy = x + width / 2, y + (index + 0.5) * height
            scale = width / w if "pad" in command else max(width / w, height / h)
            for dx in (-0.4 * width, 0.4 * width):
                for dy in (-0.4 * min(height, h * scale), 0.4 * min(height, h * scale)):
                    expected = (255 * (0.5 + dx / (scale * w)), 255 * (0.5 - dy / (scale * h)), 0)
                    assert pixel(cx + dx, cy + dy) == pytest.approx(expected, abs=6)
            assert pixel(x - 1, cy) == pixel(x + width + 1, cy) == (255, 255, 255)
            if "pad" in command:
                assert pixel(cx, cy - h * scale / 2 - 1) == (255, 255, 255)
                assert pixel(cx, cy + h * scale / 2 + 1) == (255, 255, 255)
        assert pixel(cx, y + len(sources) * height + 1) == (255, 255, 255)
