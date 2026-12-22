"""Reprint measurements in points from the top left of each page."""

import sys
from dataclasses import dataclass, field

FIT_OPTIONS = ("stretch", "pad", "crop")


@dataclass
class Layout:
    rows: int
    columns: int
    left: float
    top: float
    item_width: float
    item_height: float
    page_width: float = 612
    page_height: float = 792
    gap: float = 0
    start_count: int | None = 1
    fit: str = "stretch"
    film: bool = False
    # Video jobs use one display aspect for the whole sequence. It can differ
    # from the decoded pixel ratio, even after resizing for print.
    video_aspect: float | None = field(default=None, init=False)
    _warned_overlap: bool = field(default=False, init=False)
    _warned_bounds: bool = field(default=False, init=False)

    @property
    def capacity(self) -> int:
        return self.rows * self.columns

    def placed_size(self, width: int, height: int) -> tuple[float, float]:
        """Physical frame size in points before clipping to the cell."""
        w, h = self.item_width, self.item_height
        aspect = self.video_aspect or width / height
        if self.fit == "pad":
            return w, w / aspect
        if self.fit == "crop":
            return max(w, h * aspect), max(h, w / aspect)
        return w, h

    def check_bounds(self) -> None:
        right = self.left + self.columns * self.item_width + (self.columns - 1) * self.gap
        bottom = self.top + self.rows * self.item_height
        if self.left < 0 or self.top < 0 or right > self.page_width or bottom > self.page_height:
            print(
                f"warning: layout runs off the page. Bounds are "
                f"({self.left:g}, {self.top:g}) to ({right:g}, {bottom:g}) pt "
                f"on a {self.page_width:g} × {self.page_height:g} pt page.",
                file=sys.stderr,
            )
            self._warned_bounds = True

    def box(self, index: int, width: int, height: int) -> tuple[float, float, float, float]:
        if self.film:
            col, row = divmod(index, self.rows)
        else:
            row, col = divmod(index, self.columns)

        # Adjacent cells must use the same calculation for their shared edge.
        pitch = self.item_width + self.gap
        left = self.left + col * pitch
        right = self.left + (col + 1) * pitch - self.gap
        top = self.top + row * self.item_height
        bottom = self.top + (row + 1) * self.item_height
        if self.fit == "pad":
            inset = (self.item_height - self.placed_size(width, height)[1]) / 2
            top += inset
            bottom -= inset
            if inset < 0 and not self._warned_overlap:
                print("warning: tall frames in pad mode overlap neighboring cells.", file=sys.stderr)
                self._warned_overlap = True
            if (top < 0 or bottom > self.page_height) and not self._warned_bounds:
                print("warning: a padded frame runs off the page.", file=sys.stderr)
                self._warned_bounds = True
        return left, top, right, bottom


def film16(rows: int, film: str, fit: str) -> Layout:
    width, gap = (29.5, 24) if film == "regular" else (37.5, 16)
    return Layout(rows, 10, 30, 52, width, 21.6291, gap=gap, start_count=None, fit=fit, film=True)


def film35(perf: int, fit: str = "stretch") -> Layout:
    rows, height = (12, 53.7) if perf == 4 else (16, 40.2938)
    return Layout(rows, 4, 60, 50, 71.2, height, gap=50, start_count=None, fit=fit, film=True)


# ai/reprint.jsx in source order. Names use inches (width × height) and columns × rows.
DEFAULT_PRESET = "11x8.5-4x5"
PRESETS = {
    #                 rows, cols, left, top, item w, item h, page w, page h
    "8x11-2x5":       Layout(5, 2, 100,   69,   192,    129.6,  576, 792),
    "11x8.5-4x5":     Layout(5, 4, 60,    30,   153.6,  83.52,  792, 612),
    "11x8-5x3":       Layout(3, 5, 71.6,  93.2, 129.6,  129.6,  792, 576),
    "10.75x8-5x4":    Layout(4, 5, 64,    28.2, 129.6,  129.6,  774, 576),
    "7x9-3x4":        Layout(4, 3, 57.2,  64.2, 129.6,  129.6,  504, 648),
    "8.5x11-4x5":     Layout(5, 4, 46.8,  62,   129.6,  129.6,  612, 792),
    "8.5x11-2x5":     Layout(5, 2, 75.6,  88.8, 230.4,  120.96, 612, 792),
    "11x8.5-3x4":     Layout(4, 3, 75.6,  84.8, 230.4,  124.5,  792, 612),
    "8.5x11.5-4x5":   Layout(5, 4, 46.8,  62,   129.6,  129.6,  612, 828),
    "8x8-4x4":        Layout(4, 4, 46,    46,   129.75, 129.75, 576, 576),
    "8x11-5x3":       Layout(3, 5, 71.6,  93.2, 129.6,  129.6,  576, 792),
    "8.5x12.5-4x6":   Layout(6, 4, 46.25, 50.5, 129.6,  129.6,  612, 900),
    "8.5x11.75-4x6":  Layout(6, 4, 46.25, 36,   129.6,  129.6,  612, 846),
    "4.5x7.5-2x3":    Layout(3, 2, 32.5,  75.8, 129.6,  129.6,  324, 540),
}
