"""Read source samples once at native precision for either output format."""

import io
from pathlib import Path
import struct
import zlib

import imagecodecs
import numpy as np
from PIL import Image, ImageCms

# EXIF Orientation -> operation on source pixels, before any film flip.
TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def straight_color(color, alpha):
    """Undo TIFF associated alpha before applying a separate soft mask."""
    # uint32 fits 65535 * 65535 plus the half-divisor for rounding.
    a = alpha.astype(np.uint32)[:, :, None]
    scaled = color.astype(np.uint32) * 65535 + a // 2
    return np.minimum(scaled // np.maximum(a, 1), 65535).astype(np.uint16)


def eight_bit(data):
    if data.dtype == np.uint16:
        return ((data.astype(np.uint32) + 128) // 257).astype(np.uint8)
    return data


def _generated_rgb_chunks(png: bytes, size: tuple[int, int]) -> list[memoryview] | None:
    """Reuse just the IDATs of opaque, non-interlaced RGB8 frames from FFmpeg.

    Verify the encoder's chunk boundaries and checksums without inflating the
    image. Other inputs, including PNGs with EXIF or color keys, use samples().
    """
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or png[8:24] != struct.pack(">I4sII", 13, b"IHDR", *size):
        raise ValueError("Invalid generated PNG header")
    if png[24:29] != bytes((8, 2, 0, 0, 0)):
        return None

    view = memoryview(png)
    chunks = []
    offset = 8
    while offset + 12 <= len(png):
        length, kind = struct.unpack_from(">I4s", png, offset)
        end = offset + 8 + length
        if end + 4 > len(png):
            raise ValueError("Truncated generated PNG chunk")
        if zlib.crc32(view[offset + 4:end]) != struct.unpack_from(">I", png, end)[0]:
            raise ValueError("Generated PNG checksum mismatch")
        if kind == b"IDAT":
            chunks.append(view[offset + 8:end])
        elif kind == b"IEND":
            if length or end + 4 != len(png) or sum(map(len, chunks)) < 8:
                raise ValueError("Invalid generated PNG data")
            return chunks
        elif offset != 8:
            if chunks or kind not in (b"pHYs", b"iCCP", b"cHRM", b"gAMA", b"sRGB", b"cICP"):
                return None
        offset = end + 4
    raise ValueError("Missing generated PNG end marker")


class Frame:
    def __init__(self, image: Image.Image, path: Path, *, generated=False):
        self.image = image
        self.path = path
        self._png = None
        self.idat = None
        if generated and image.format == "PNG" and image.mode == "RGB":
            self._png = path.read_bytes()
            self.idat = _generated_rgb_chunks(self._png, image.size)
        self.tiff16 = image.format == "TIFF" and image.tag_v2.get(258, (8,))[0] == 16
        # Pillow applies TIFF orientation during load. The native 16-bit
        # decoder instead returns storage order, including the original axes.
        if self.idat is not None:
            # getexif() would force Pillow to decompress the entire PNG.
            self.orientation = 1
        elif image.format == "TIFF" and not self.tiff16:
            image.load()
            self.orientation = 1
        else:
            self.orientation = image.getexif().get(274, 1)
        if self.tiff16:
            self.size = image.tag_v2[256], image.tag_v2[257]
        else:
            self.size = image.size
        self.display_size = self.size[::-1] if self.orientation in (5, 6, 7, 8) else self.size

    def samples(self):
        """Return H×W×channels samples and optional H×W straight alpha."""
        image = self.image
        # Pillow reduces 16-bit RGB and color keys before we can extract alpha.
        if image.format == "PNG":
            data = imagecodecs.png_decode(self._png or self.path.read_bytes())
        elif self.tiff16:
            data = imagecodecs.tiff_decode(self.path.read_bytes(), index=0)
            if image.tag_v2.get(284) == 2 and data.ndim == 3:  # separate planes
                data = data.transpose(1, 2, 0)
        else:
            if image.mode == "P":
                image = image.convert("RGBA" if image.has_transparency_data else "RGB")
            elif image.mode == "1":
                image = image.convert("L")
            data = np.asarray(image)

        if data.ndim == 2:
            data = data[:, :, None]
        if (data.dtype not in (np.uint8, np.uint16)
                or data.shape[:2] != self.size[::-1]
                or data.ndim != 3 or data.shape[2] not in (1, 2, 3, 4)):
            raise ValueError("expected 8- or 16-bit grayscale, RGB, Lab or CMYK samples")
        alpha = None
        if data.shape[2] in (2, 4) and image.mode != "CMYK":
            alpha = data[:, :, -1]
            data = data[:, :, :-1]
            if self.tiff16 and image.tag_v2.get(338) == (1,):
                data = straight_color(data, alpha)
        return data, alpha

    def srgb(self) -> Image.Image:
        image = self.image
        profile = image.info.get("icc_profile")
        alpha = None
        if image.format != "JPEG":
            pixels, alpha = self.samples()
            mode = "LAB" if image.mode == "LAB" else {1: "L", 3: "RGB", 4: "CMYK"}[pixels.shape[2]]
            image = Image.frombytes(mode, self.size, eight_bit(pixels).tobytes())
        if profile or image.mode == "LAB":
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile)) if profile else ImageCms.createProfile("LAB")
            image = ImageCms.profileToProfile(image, source, ImageCms.createProfile("sRGB"), outputMode="RGB")
        else:
            image = image.convert("RGB")
        if alpha is not None:
            image.putalpha(Image.fromarray(eight_bit(alpha)))
        if self.orientation in TRANSPOSE:
            image = image.transpose(TRANSPOSE[self.orientation])
        return image
