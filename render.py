"""Place one frame at a time, staging the job until every input has decoded."""

from itertools import batched
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from PIL import Image, ImageCms, ImageDraw, ImageFont

from frame import Frame
from layout import Layout
from pdf import PDF
from printer import BrotherCheck


def frames(layout, paths, check, on_frame=None, *, generated=False):
    formats = ["PNG"] if layout.film else ["PNG", "JPEG", "TIFF"]
    for index, path in enumerate(paths):
        if on_frame:
            on_frame()
        try:
            with Image.open(path, formats=formats) as image:
                frame = Frame(image, path, generated=generated)
                box = layout.box(index, *frame.display_size)
                if check:
                    check.observe(frame, box)
                yield frame, box
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise ValueError(f"Cannot read {path}: {error}") from error


def tiff_page(layout, placements, index, dpi, output):
    def px(pt):
        return round(pt * dpi / 72)

    size = px(layout.page_width), px(layout.page_height)
    if min(size) < 1:
        raise ValueError("Page is smaller than a pixel at this DPI")
    page = Image.new("RGB", size, "white")
    if layout.start_count is not None:
        try:
            font = ImageFont.truetype("Arial.ttf", max(1, px(24)))
        except OSError:
            font = ImageFont.load_default(size=max(1, px(24)))
        ImageDraw.Draw(page).text((px(20), px(30)), str(layout.start_count + index),
                                  font=font, fill="black", anchor="lt")

    for source, box in placements:
        left, top, right, bottom = map(px, box)
        if right <= left or bottom <= top:
            raise ValueError(f"{source.path} is smaller than a pixel at this DPI")
        try:
            frame = source.srgb()
        except (ImageCms.PyCMSError, OSError, RuntimeError, SyntaxError, ValueError) as error:
            raise ValueError(f"Cannot read {source.path}: {error}") from error
        target = right - left, bottom - top
        region = None
        if layout.fit == "crop":
            # Crop a centered fraction of the source pixels. Their display
            # aspect need not match the raster's width/height ratio.
            w, h = layout.placed_size(*frame.size)
            x = frame.width * (1 - layout.item_width / w) / 2
            y = frame.height * (1 - layout.item_height / h) / 2
            region = (x, y, frame.width - x, frame.height - y)
        frame = frame.resize(target, Image.Resampling.LANCZOS, box=region)
        if layout.film:
            frame = frame.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        page.paste(frame, (left, top), frame if frame.mode == "RGBA" else None)
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    page.save(output, dpi=(dpi, dpi), compression="tiff_adobe_deflate", icc_profile=profile)


def render(layout: Layout, paths: list[Path], output: Path, format: str, dpi: int,
           check: BrotherCheck | None = None, *, on_frame=None, generated=False):
    """Set generated only for fresh FFmpeg frames in the job's private directory."""
    pages = batched(paths, layout.capacity)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp)
        if format == "pdf":
            with (staging / "print.pdf").open("wb") as file:
                pdf = PDF(file, layout)
                for index, batch in enumerate(pages):
                    pdf.page(frames(layout, batch, check, on_frame, generated=generated), index)
                pdf.finish(pick_tray=bool(check and check.paper))
            (staging / "print.pdf").replace(output)
        else:
            if output.exists() and (
                not output.is_dir() or any(output.glob("page-*.tif", case_sensitive=False))
            ):
                raise ValueError(f"Choose a directory without existing page-*.tif files: {output}")
            for index, batch in enumerate(pages):
                placements = frames(layout, batch, check, on_frame, generated=generated)
                tiff_page(layout, placements, index, dpi, staging / f"page-{index + 1:04d}.tif")
            output.mkdir(exist_ok=True)
            # Publish in order so concurrent jobs contend on the first page.
            # Unlike rename, a hard link never replaces a file created after preflight.
            for page in sorted(staging.iterdir()):
                target = output / page.name
                try:
                    target.hardlink_to(page)
                except FileExistsError:
                    raise
                except OSError:
                    # Some removable drives and network shares do not support links.
                    with page.open("rb") as source, target.open("xb") as dest:
                        copyfileobj(source, dest)
