"""Stream a print PDF, retaining only object offsets and page references.

Image data goes straight to the output. A cross-reference stream with 64-bit
offsets also works for large sequences beyond the 10 GB classic xref limit.
"""

import hashlib
import struct
import zlib
from typing import BinaryIO

import numpy as np

from frame import Frame
from layout import Layout


def number(value: float) -> str:
    # PDF numbers can't use scientific notation.
    return f"{value:.9f}".rstrip("0").rstrip(".")


# EXIF transformations of the unit square in PDF's bottom-left coordinate
# system. Applying them after placement preserves the original JPEG stream.
ORIENTATION_MATRIX = {
    2: "-1 0 0 1 1 0",
    3: "-1 0 0 -1 1 1",
    4: "1 0 0 -1 0 1",
    5: "0 -1 -1 0 1 1",
    6: "0 -1 1 0 0 1",
    7: "0 1 1 0 0 0",
    8: "0 1 -1 0 1 0",
}
LAB = "[/Lab << /WhitePoint [0.9642 1 0.8249] /Range [-128 127 -128 127] >>]"


def compress(samples):
    # PDF stores 16-bit components most significant byte first.
    if samples.dtype == np.uint16:
        samples = samples.astype(">u2", copy=False)
    return zlib.compress(samples.tobytes(), level=3)


class PDF:
    def __init__(self, file: BinaryIO, layout: Layout):
        self.file = file
        self.layout = layout
        file.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        self.offsets = [0, 0]  # object 0 is free, reserve 1 for the page tree
        self.pages = []
        self.profiles = {}

    def obj(self, fields: str, stream: bytes | None = None) -> str:
        ref = len(self.offsets)
        self.offsets.append(self.file.tell())
        self.file.write(f"{ref} 0 obj\n<< {fields}".encode())
        if stream is None:
            self.file.write(b" >>\n")
        else:
            self.file.write(f" /Length {len(stream)} >>\nstream\n".encode())
            self.file.write(stream)
            self.file.write(b"\nendstream\n")
        self.file.write(b"endobj\n")
        return f"{ref} 0 R"

    def colorspace(self, channels, profile, lab):
        device = LAB if lab else {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}[channels]
        if not profile:
            return device
        key = (device, hashlib.sha256(profile).digest())
        if key not in self.profiles:
            self.profiles[key] = self.obj(f"/N {channels} /Alternate {device}", profile)
        return f"[/ICCBased {self.profiles[key]}]"

    def image(self, frame: Frame) -> str:
        image = frame.image
        width, height = frame.size
        profile = image.info.get("icc_profile")
        lab = image.mode == "LAB"
        fields = f"/Type /XObject /Subtype /Image /Width {width} /Height {height}"
        if image.format == "JPEG":
            image.load()  # catch truncated data even though the compressed bytes pass through
            channels = len(image.getbands())
            data = frame.path.read_bytes()
            fields += " /Filter /DCTDecode /BitsPerComponent 8"
            if image.mode == "CMYK" and "adobe" in image.info:
                fields += " /Decode [1 0 1 0 1 0 1 0]"
        elif frame.idat is not None:
            # One zlib stream across all PNG chunks, with a filter byte per row.
            channels = 3
            data = b"".join(frame.idat)
            fields += (" /Filter /FlateDecode /BitsPerComponent 8"
                       f" /DecodeParms << /Predictor 15 /Colors 3 /Columns {width} /BitsPerComponent 8 >>")
        else:
            pixels, alpha = frame.samples()
            channels = pixels.shape[2]
            fields += f" /Filter /FlateDecode /BitsPerComponent {pixels.itemsize * 8}"
            if alpha is not None:
                mask = self.obj(fields + " /ColorSpace /DeviceGray", compress(alpha))
                fields += f" /SMask {mask}"
            if lab:
                # TIFF stores a* and b* as signed bytes. PDF offsets them by 128.
                pixels = pixels.copy()
                pixels[:, :, 1:] ^= 128
                if not profile:
                    fields += " /Decode [0 100 -128 127 -128 127]"
            data = compress(pixels)
        space = self.colorspace(channels, profile, lab)
        return self.obj(f"{fields} /ColorSpace {space}", data)

    def page(self, frames, index):
        layout = self.layout
        height = layout.page_height
        resources = []
        commands = []
        if layout.start_count is not None:
            resources.append("/Font << /F << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >>")
            # TextFrame.position is top-left. PDF text uses a baseline.
            baseline = height - 30 - 24 * 0.718
            commands.append(f"BT /F 24 Tf 20 {number(baseline)} Td ({layout.start_count + index}) Tj ET")

        resources.append("/XObject <<")
        for i, (frame, box) in enumerate(frames):
            try:
                ref = self.image(frame)
            except (OSError, RuntimeError, SyntaxError, ValueError) as error:
                if isinstance(error, OSError) and error.errno is not None:
                    raise  # e.g. disk full while writing the PDF
                raise ValueError(f"Cannot read {frame.path}: {error}") from error
            resources.append(f"/I{i} {ref}")
            left, top, right, bottom = box
            # Horizontal mirror then 180° rotation leaves x alone and negates y.
            if layout.film:
                top, bottom = bottom, top
            matrix = (right - left, 0, 0, bottom - top, left, height - bottom)
            commands.append(f"q {' '.join(map(number, matrix))} cm")
            if layout.fit == "crop":
                # Clip the unit square in cell coordinates, then enlarge the
                # native image around its center along the overflowing axis.
                w, h = frame.display_size
                ratio = (w / h) / (layout.item_width / layout.item_height)
                sx, sy = max(1, ratio), max(1, 1 / ratio)
                cover = (sx, 0, 0, sy, (1 - sx) / 2, (1 - sy) / 2)
                commands.append(f"0 0 1 1 re W n {' '.join(map(number, cover))} cm")
            if frame.orientation in ORIENTATION_MATRIX:
                commands.append(f"{ORIENTATION_MATRIX[frame.orientation]} cm")
            commands.append(f"/I{i} Do Q")
        resources.append(">>")
        content = self.obj("", "\n".join(commands).encode())
        self.pages.append(self.obj(
            f"/Type /Page /Parent 1 0 R /MediaBox [0 0 {number(layout.page_width)} {number(height)}] "
            f"/Resources << {' '.join(resources)} >> /Contents {content}"
        ))

    def finish(self, *, pick_tray=False):
        self.offsets[1] = self.file.tell()
        self.file.write((
            f"1 0 obj\n<< /Type /Pages /Count {len(self.pages)} /Kids [{' '.join(self.pages)}] >>\nendobj\n"
        ).encode())
        prefs = "/PrintScaling /None"
        if pick_tray:
            prefs += " /PickTrayByPDFSize true"
        root = self.obj(f"/Type /Catalog /Pages 1 0 R /ViewerPreferences << {prefs} >>")
        start = self.file.tell()
        entries = bytearray(struct.pack(">BQH", 0, 0, 65535))
        for offset in self.offsets[1:] + [start]:
            entries.extend(struct.pack(">BQH", 1, offset, 0))
        self.obj(f"/Type /XRef /W [1 8 2] /Size {len(self.offsets)+1} /Root {root}", entries)
        self.file.write(f"startxref\n{start}\n%%EOF\n".encode())
