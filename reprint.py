"""Lay out a folder of frames on print-ready sheets."""

import argparse
import math
import re
import stat
from dataclasses import replace
from pathlib import Path

from layout import DEFAULT_PRESET, FIT_OPTIONS, PRESETS, Layout, film16, film35
from printer import BrotherCheck
from render import render


def natural_key(path: Path):
    parts = re.split(r"(\d+)", path.name.casefold())
    return [int(part) if part.isdecimal() else part for part in parts], path.name


def inputs(folder: Path, film: bool) -> list[Path]:
    extensions = {".png"} if film else {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
    paths = []
    for path in folder.iterdir():
        if path.name.startswith(".") or path.suffix.casefold() not in extensions:
            continue
        # Include the Finder's hidden flag on macOS.
        info = path.stat()
        hidden = getattr(info, "st_flags", 0) & stat.UF_HIDDEN
        if stat.S_ISREG(info.st_mode) and not hidden:
            paths.append(path)

    if not paths:
        kinds = "PNG" if film else "PNG, JPEG or TIFF"
        raise ValueError(f"No {kinds} images found in {folder}")
    return sorted(paths, key=natural_key, reverse=film)


def positive_int(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def points(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError("expected a finite number of points")
    return value


def positive_points(text: str) -> float:
    value = points(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("expected a positive number of points")
    return value


GRID_OPTIONS = {
    "rows": positive_int,
    "columns": positive_int,
    "left": points,
    "top": points,
    "item-width": positive_points,
    "item-height": positive_points,
    "page-width": positive_points,
    "page-height": positive_points,
    "start-count": int,
}


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("input", type=Path, help="folder of frames")
    common.add_argument("-o", "--output", type=Path, required=True, help="PDF file or TIFF directory")
    common.add_argument("--format", choices=["pdf", "tiff"], default="pdf", help="default: pdf")
    common.add_argument("--dpi", type=positive_int, default=600, help="TIFF resolution (default: 600)")

    common.add_argument(
        "--printer", type=str.lower, choices=["hl-l3210cw"],
        help="check Brother AirPrint margins, paper and effective resolution without scaling",
    )

    small = modes.add_parser("16mm", parents=[common], help="Regular 16 or Super 16 strips (PNG)")
    small.add_argument("--frames-per-column", type=positive_int, default=30, help="default: 30")
    small.add_argument("--film", choices=["regular", "super"], default="regular", help="default: regular")

    large = modes.add_parser("35mm", parents=[common], help="35mm strips (PNG)")
    large.add_argument("--perf", type=int, choices=[4, 3], default=4, help="default: 4")
    for film in (small, large):
        film.add_argument(
            "--fit", choices=FIT_OPTIONS, default="stretch",
            help="stretch to the cell (default), pad to fit the width, or crop from the center to fill",
        )

    grid = modes.add_parser(
        "grid",
        parents=[common],
        help="numbered sheets (PNG, JPEG, TIFF)",
        epilog="Available presets include " + ", ".join(PRESETS) + ".",
    )
    grid.add_argument(
        "--preset", metavar="NAME", choices=PRESETS, default=DEFAULT_PRESET,
        help="width x height in inches, then columns x rows (default: %(default)s)",
    )
    overrides = grid.add_argument_group(
        "preset overrides", "Sizes and offsets in points, measured from the top left."
    )
    for name, parse in GRID_OPTIONS.items():
        overrides.add_argument(f"--{name}", type=parse, default=argparse.SUPPRESS)
    return cli


def layout_for(args: argparse.Namespace) -> Layout:
    if args.mode == "16mm":
        return film16(args.frames_per_column, args.film, args.fit)
    if args.mode == "35mm":
        return film35(args.perf, args.fit)
    overrides = {k: v for k, v in vars(args).items() if k.replace("_", "-") in GRID_OPTIONS}
    return replace(PRESETS[args.preset], **overrides)


def main() -> None:
    cli = parser()
    args = cli.parse_args()
    try:
        layout = layout_for(args)
        paths = inputs(args.input, layout.film)
        if args.output.exists():
            if args.format == "tiff" and args.output.samefile(args.input):
                raise ValueError("Choose a TIFF output directory separate from the input folder")
            if args.format == "pdf" and any(args.output.samefile(path) for path in paths):
                raise ValueError(f"Output would overwrite an input image: {args.output}")
        layout.check_bounds()
        check = BrotherCheck(layout) if args.printer else None
        render(layout, paths, args.output, args.format, args.dpi, check)
        if check:
            check.report(args.dpi if args.format == "tiff" else None)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
