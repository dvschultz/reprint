"""Optional file checks for the Brother HL-L3210CW AirPrint driver."""

from math import ceil
import sys

from layout import Layout


# The AirPrint imageable area starts 4.32 mm from each edge. This is a
# little more conservative than Brother's published 4.23 mm for Letter.
MARGIN = 4.32 * 72 / 25.4
DPI = 600
PAPER = {
    (612, 792): "Letter",
    (612, 1008): "Legal",
    (522, 756): "Executive",
    (612, 936): "Folio",
    (595, 842): "A4",
    (420, 595): "A5",
    (298, 420): "A6",
}


class BrotherCheck:
    """Observe actual placements, including pad overhang, without changing them."""

    def __init__(self, layout: Layout):
        self.layout = layout
        self.width, self.height = sorted((layout.page_width, layout.page_height))
        self.paper = PAPER.get((round(self.width), round(self.height)))
        self.clearance = float("inf")
        self.min_ppi = float("inf")
        self.clipped = 0

    def observe(self, frame, box):
        left, top, right, bottom = box
        edge = min(left, top, self.layout.page_width - right, self.layout.page_height - bottom)
        if edge < MARGIN:
            self.clipped += 1
        if edge < self.clearance:
            self.clearance = edge
            self.closest = frame.path.name
        width, height = frame.display_size
        w, h = self.layout.placed_size(width, height)
        ppi = min(width * 72 / w, height * 72 / h)
        if ppi < self.min_ppi - 1e-6:
            self.min_ppi = ppi
            self.lowest = frame.path.name
            self.target = ceil(w * DPI / 72 - 1e-8), ceil(h * DPI / 72 - 1e-8)

    def report(self, tiff_dpi=None, *, file=None):
        def log(message):
            print(message, file=file or sys.stderr)

        size = f"{self.width / 72:g} × {self.height / 72:g} in"
        log(f"Brother HL-L3210CW · {self.paper or 'custom paper'} ({size}) · "
            f"AirPrint RGB, {DPI} DPI, print at 100% with fitting off.")
        if not (216 <= self.width <= 612 and 360 <= self.height <= 1008):
            log("warning: sheet is outside AirPrint's supported range of 3–8.5 × 5–14 in.")
        elif not self.paper:
            log("Select the matching custom paper size and use manual feed.")
        if self.clipped:
            subject = "1 frame extends" if self.clipped == 1 else f"{self.clipped} frames extend"
            log(f"warning: {subject} into the {MARGIN:.2f} pt printer margin. "
                f"Minimum edge clearance: {self.clearance:.2f} pt ({self.closest}).")
        else:
            log(f"All frames clear the printer margin by at least {self.clearance - MARGIN:.2f} pt.")
        log(f"Lowest source resolution at print size: {self.min_ppi:.1f} PPI ({self.lowest}).")
        if self.min_ppi < DPI - 1e-6:
            w, h = self.target
            log(f"For {DPI} PPI at that size, use a source at least {w} × {h} px.")
        if tiff_dpi is not None and tiff_dpi != DPI:
            log(f"warning: TIFF is {tiff_dpi} DPI. Use --dpi {DPI} to match AirPrint.")
