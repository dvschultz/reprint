"""Measure the printed pixels independently of the reprint implementation."""

import csv
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader

from generate_frames import border_color, generate

HERE = Path(__file__).parent
SCALE = 600 / 72


@dataclass(frozen=True)
class Sheet:
    command: str
    rows: int
    columns: int
    left: float
    top: float
    width: float
    height: float
    gap: float = 0
    page_width: float = 612
    page_height: float = 792

    @property
    def mode(self):
        return self.command.split()[0]


def grid_sheets():
    # Snapshot of all 14 blocks in ai/reprint.jsx at adobe-hut commit 7e4a6a2.
    # Keep the measurements independent of the tool's preset definitions.
    with (HERE / "fixtures/grid.csv").open(newline="") as source:
        layouts = list(csv.DictReader(source))
    assert len(layouts) == 14
    for values in layouts:
        rows, columns = int(values["rows"]), int(values["columns"])
        w, h = float(values["ab_w"]), float(values["ab_h"])
        name = f"{w / 72:g}x{h / 72:g}-{columns}x{rows}"
        yield Sheet(f"grid --preset {name}", rows, columns,
                    float(values["start_left"]), float(values["start_top"]),
                    float(values["item_width"]), float(values["item_height"]),
                    page_width=w, page_height=h)


# Literal dialog branches from ai/reprint-{16,35}mm.jsx.
SHEETS = [
    Sheet("16mm", 30, 10, 30, 52, 29.5, 21.6291, 24),
    Sheet("16mm --film super", 30, 10, 30, 52, 37.5, 21.6291, 16),
    Sheet("16mm --fit pad", 30, 10, 30, 52, 29.5, 21.6291, 24),
    Sheet("16mm --film super --fit pad --frames-per-column 29", 29, 10,
          30, 52, 37.5, 21.6291, 16),
    Sheet("35mm --perf 4", 12, 4, 60, 50, 71.2, 53.7, 50),
    Sheet("35mm --perf 3", 16, 4, 60, 50, 71.2, 40.2938, 50),
    *grid_sheets(),
]


def edge(image, number, axis, position, cross, end):
    """Find the first or one-past-last pixel of this particular frame."""
    rgb = border_color(number)
    matches = []
    for i in range(round(position) - 4, round(position) + 4):
        xy = (i, cross) if axis == "x" else (cross, i)
        if image.getpixel(xy) == rgb:
            matches.append(i)
    assert matches, f"Missing frame {number} at {axis}={position}, cross={cross}"
    return max(matches) + 1 if end else min(matches)


def check_pdf(output, sheet):
    # Even placements that are clipped by the page (reprint.jsx:132) must have
    # exact point coordinates. The renderer can only measure the visible edges.
    pdf = PdfReader(output, strict=True)
    assert len(pdf.pages) == 2
    for index, page in enumerate(pdf.pages):
        assert list(page.mediabox) == [0, 0, sheet.page_width, sheet.page_height]
        film = sheet.mode != "grid"
        assert page.extract_text().strip() == ("" if film else str(index + 1))
        transforms = [args for args, op in page.get_contents().operations if op == b"cm"]
        assert len(transforms) == (1 if index else sheet.rows * sheet.columns)
        for slot, matrix in enumerate(transforms):
            if film:
                col, row = divmod(slot, sheet.rows)
            else:
                row, col = divmod(slot, sheet.columns)
            x = sheet.left + col * (sheet.width + sheet.gap)
            y = sheet.page_height - sheet.top - (row + 0.5) * sheet.height
            h = sheet.width * 180 / 320 if "--fit pad" in sheet.command else sheet.height
            if film:
                h = -h
            assert list(map(float, matrix)) == pytest.approx(
                [sheet.width, 0, 0, h, x, y - h / 2], abs=1e-8
            )


def measure_page(image, sheet, page):
    assert image.size == (round(sheet.page_width * SCALE), round(sheet.page_height * SCALE))
    film = sheet.mode != "grid"
    # Isolate page numbers in the left margin, excluding all frame rectangles.
    label = image.crop(tuple(round(pt * SCALE) for pt in (18, 26, 32, 52)))
    assert bool(ImageChops.invert(label).getbbox()) == (not film)
    capacity = sheet.rows * sheet.columns
    worst = 0
    boundaries = {}
    for slot in range(capacity if page == 1 else 1):
        if film:
            col, row = divmod(slot, sheet.rows)
            number = capacity + 1 - ((page - 1) * capacity + slot)
        else:
            row, col = divmod(slot, sheet.columns)
            number = (page - 1) * capacity + slot + 1

        left = (sheet.left + col * (sheet.width + sheet.gap)) * SCALE
        if left >= image.width:
            continue  # reprint.jsx:132, column 5 is entirely outside the page.
        width = sheet.width * SCALE
        height = width * 180 / 320 if "--fit pad" in sheet.command else sheet.height * SCALE
        top = (sheet.top + (row + 0.5) * sheet.height) * SCALE - height / 2

        # Check cyan TOP and amber LEFT in every frame, including page two.
        def sample(x, y):
            return image.getpixel((round(left + width * x), round(top + height * y)))

        assert sample(0.25, 0.85 if film else 0.15) == (110, 231, 255), number
        assert sample(0.10, 0.41 if film else 0.59) == (255, 191, 64), number

        # Probe each edge in three places. Adjacent frames have distinct
        # borders, so a white seam fails even if both edges are within 1 px.
        for fraction in (0.25, 0.5, 0.75):
            x = round(left + width * fraction)
            y = round(top + height * fraction)
            for axis, start, end, cross in (
                ("x", left, left + width, y), ("y", top, top + height, x)
            ):
                for pos, is_end in ((start, False), (end, True)):
                    if axis == "x" and pos >= image.width:
                        continue  # Column 4 is clipped in the same preset.
                    actual = edge(image, number, axis, pos, cross, is_end)
                    key = (axis, round(pos, 6), cross)
                    assert boundaries.setdefault(key, actual) == actual, (number, key)
                    error = abs(actual - pos)
                    assert error <= 1 + 1e-8, (number, axis, pos, actual)
                    worst = max(worst, error)
    return worst


@pytest.fixture(scope="module")
def maxima():
    errors = {}
    yield errors
    for (mode, fmt), value in sorted(errors.items()):
        print(f"\n{mode} {fmt} maximum edge error at 600 DPI = {value:.6f} px")


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda s: s.command)
@pytest.mark.parametrize("fmt", ["pdf", "tiff"])
def test_printed_edges(tmp_path, sheet, fmt, maxima):
    folder = tmp_path / "frames"
    generate(folder, sheet.rows * sheet.columns + 1, pad_names=False)
    output = tmp_path / ("print.pdf" if fmt == "pdf" else "pages")
    command = [sys.executable, HERE / "reprint.py", *sheet.command.split(), folder,
               "-o", output, "--format", fmt]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    if "8x11-5x3" in sheet.command:
        assert "warn" in result.stderr.lower()

    if fmt == "pdf":
        check_pdf(output, sheet)
        subprocess.run(["pdftoppm", "-r", "600", output, tmp_path / "sheet"], check=True)
        pages = sorted(tmp_path.glob("sheet-*.ppm"))
    else:
        pages = sorted(output.glob("*.tif"))
    assert len(pages) == 2
    for page, path in enumerate(pages, start=1):
        with Image.open(path) as image:
            if fmt == "tiff":
                assert image.info["dpi"] == (600, 600)
            error = measure_page(image, sheet, page)
            key = (sheet.mode, fmt)
            maxima[key] = max(maxima.get(key, 0), error)
        path.unlink()  # Don't retain uncompressed 600 DPI rasters between cases.
