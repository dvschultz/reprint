"""Generate the app icon from Reprint's stacked film logo and collect notices."""

from importlib.metadata import distribution
import os
from pathlib import Path
import shutil
import sysconfig

from PIL import Image, ImageDraw, ImageFilter

build = Path(os.environ["REPRINT_BUILD_DIR"])
output = build / "Notices"
output.mkdir(exist_ok=True)
for name in ("numpy", "pillow", "imagecodecs", "pyobjc-framework-cocoa", "pyinstaller"):
    package = distribution(name)
    folder = output / f"{name}-{package.version}"
    for entry in package.files:
        if "licenses" in entry.parts:
            relative = Path(*entry.parts[entry.parts.index("licenses") + 1 :])
            (folder / relative).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(entry.locate(), folder / relative)

shutil.copyfile(
    Path(sysconfig.get_path("stdlib"), "LICENSE.txt"), output / "Python.txt"
)
ffmpeg = output / "FFmpeg"
ffmpeg.mkdir(exist_ok=True)
for path in (
    build / "ffmpeg-9.1.tar.xz",
    build / "ffmpeg-9.1/COPYING.LGPLv2.1",
    build / "ffmpeg-9.1/LICENSE.md",
    Path("macos/ffmpeg.sh"),
):
    shutil.copyfile(path, ffmpeg / path.name)
(ffmpeg / "README.txt").write_text(
    "Reprint includes FFmpeg and ffprobe 9.1 from https://ffmpeg.org/\n"
    "They run as separate programs on this Mac. The unmodified source archive,\n"
    "build script and license are here. To rebuild, unpack the archive, then run\n"
    f"REPRINT_ARCH={os.environ['REPRINT_ARCH']} bash ../ffmpeg.sh from its directory\n"
    "with Xcode Command Line Tools installed. Intel builds also require NASM.\n"
)

icon = Image.new("RGBA", (1024, 1024))
draw = ImageDraw.Draw(icon)
draw.rounded_rectangle((106, 118, 918, 930), 190, "#27140842")
icon = icon.filter(ImageFilter.GaussianBlur(20))
draw = ImageDraw.Draw(icon)
draw.rounded_rectangle((100, 100, 924, 924), 190, "#FBF9F6")
draw.rounded_rectangle((204, 239, 759, 690), 46, "#a62c0a")
draw.rounded_rectangle((272, 309, 827, 760), 54, "#FBF9F6")
draw.rounded_rectangle((300, 337, 855, 788), 40, "#e94816")
for x in range(332, 830, 76):
    for y in (369, 720):
        draw.rounded_rectangle((x, y, x + 36, y + 35), 6, "white")
draw.polygon(((507, 452), (507, 671), (690, 562)), fill="white")
icon.save(build / "Reprint.icns")
icon.save(build / "icon.png")
