"""The optional Brother check must never change registration or start printing."""

from dataclasses import replace

from PIL import Image, ImageChops
from pypdf import PdfReader

from layout import DEFAULT_PRESET, PRESETS
from render import render
from test_reprint import run


def test_printer_preserves_film_pdf_geometry(tmp_path):
    Image.new("RGB", (320, 180), "red").save(tmp_path / "frame.png")
    run("16mm", tmp_path, "-o", tmp_path / "normal.pdf")
    report = run("16mm", tmp_path, "-o", tmp_path / "checked.pdf", "--printer", "HL-L3210CW")
    assert "Letter" in report and "17.75 pt" in report
    assert "599.2 PPI" in report and "246 × 181 px" in report
    original = PdfReader(tmp_path / "normal.pdf")
    checked = PdfReader(tmp_path / "checked.pdf")
    prefs = checked.root_object["/ViewerPreferences"]
    assert prefs["/PrintScaling"] == "/None"
    assert prefs["/PickTrayByPDFSize"].value is True
    assert original.pages[0].get_contents().get_data() == checked.pages[0].get_contents().get_data()
    assert original.pages[0].mediabox == checked.pages[0].mediabox


def test_printer_checks_actual_padded_frames_across_pages(tmp_path):
    for n in range(11):
        Image.new("RGB", (400, 1600 if n == 0 else 200)).save(tmp_path / f"{n}.png")
    report = run("16mm", tmp_path, "-o", tmp_path / "sheets.pdf", "--printer", "hl-l3210cw",
                 "--fit", "pad", "--frames-per-column", "1")
    assert "1 frame extends" in report and "0.png" in report
    assert "600 PPI at that size" not in report


def test_printer_warns_for_custom_grid_inside_paper_but_outside_printable_area(tmp_path):
    for n in range(16):
        Image.new("RGB", (32, 18)).save(tmp_path / f"{n}.png")
    report = run("grid", tmp_path, "-o", tmp_path / "sheets.pdf", "--printer", "hl-l3210cw",
                 "--preset", "8x8-4x4")
    assert "manual feed" in report and "7 frames extend" in report
    assert "11.00 pt" in report and "12.25 pt" in report
    prefs = PdfReader(tmp_path / "sheets.pdf").root_object["/ViewerPreferences"]
    assert "/PickTrayByPDFSize" not in prefs


def test_printer_honors_explicit_tiff_dpi_and_checks_landscape(tmp_path):
    Image.new("RGB", (100, 100), "yellow").save(tmp_path / "frame.png")
    args = ["grid", tmp_path, "--dpi", "72", "--format", "tiff", "-o"]
    run(*args, tmp_path / "original")
    report = run(*args, tmp_path / "checked", "--printer", "hl-l3210cw")
    assert "Letter" in report and "1280 × 696 px" in report and "--dpi 600" in report
    with (Image.open(tmp_path / "original/page-0001.tif") as first,
          Image.open(tmp_path / "checked/page-0001.tif") as second):
        assert first.info["dpi"] == second.info["dpi"] == (72, 72)
        assert ImageChops.difference(first, second).getbbox() is None
    report = run(*args, tmp_path / "wide", "--printer", "hl-l3210cw", "--page-width", "1080")
    assert "supported range" in report


def test_grid_numbering_does_not_select_film(tmp_path):
    layout = replace(PRESETS[DEFAULT_PRESET], start_count=None)
    assert not layout.film
    path = tmp_path / "input.jpg"
    Image.new("RGB", (40, 24)).save(path)
    output = tmp_path / "unnumbered.pdf"
    render(layout, [path, path], output, "pdf", 600)
    page = PdfReader(output).pages[0]
    assert not page.extract_text().strip()
    assert b"153.6 0 0 83.52 213.6 498.48 cm" in page.get_contents().get_data()
