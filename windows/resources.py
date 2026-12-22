"""Prepare the pinned x64 video tools, dependency notices, and Windows icon."""

from hashlib import file_digest
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys
import sysconfig
from urllib.request import urlopen
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFilter

BUILD = Path(__file__).resolve().parents[1] / "build" / "windows"
NOTICES = BUILD / "Notices"
FFMPEG = "ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-shared-9.1"
# Month-end release, not the rolling latest package.
BINARY_URL = (
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/"
    f"autobuild-2026-11-30-12-45/{FFMPEG}.zip"
)
SOURCE_URL = "https://codeload.github.com/FFmpeg/FFmpeg/tar.gz/b19b76de5528db185d0887a931957afbb16d3194"
RECIPE_URL = "https://codeload.github.com/FFmpeg-Builds/FFmpeg-Builds/tar.gz/c749f2e6531ef8ff4b83c5babe7af739d5243aa6"


def verified_download(url, path, sha256):
    def matches(file):
        with file.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest() == sha256

    if path.is_file() and matches(path):
        return
    staging = path.with_suffix(".partial")
    print(f"Downloading {url}", flush=True)
    try:
        with urlopen(url, timeout=120) as response, staging.open("wb") as output:
            shutil.copyfileobj(response, output)
        if not matches(staging):
            raise ValueError(f"SHA256 mismatch for {url}")
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def video_tools():
    notices = NOTICES / "FFmpeg"
    notices.mkdir(parents=True, exist_ok=True)
    verified_download(
        BINARY_URL,
        BUILD / "ffmpeg.zip",
        "6a8af335105d39a89a4314b03d913e5e2d37a54301ba3c88e9d4a02b04fdced7",
    )
    verified_download(
        SOURCE_URL,
        notices / "ffmpeg-src.tar.gz",
        "aab7b57247ee1720666494eb857fe779e43ff41284c897ac08f9b64de5b0b3e5",
    )
    verified_download(
        RECIPE_URL,
        notices / "ffmpeg-build-scripts.tar.gz",
        "ab069bc6e1e6929c1693620ce5c1d183994b3695ddfecb2709af214833486f17",
    )
    tools = BUILD / "tools"
    if tools.exists():
        shutil.rmtree(tools)
    tools.mkdir()
    with ZipFile(BUILD / "ffmpeg.zip") as archive:
        (notices / "LICENSE.txt").write_bytes(archive.read(f"{FFMPEG}/LICENSE.txt"))
        for entry in archive.namelist():
            path = Path(entry)
            if entry.startswith(f"{FFMPEG}/bin/") and (
                path.name in ("ffmpeg.exe", "ffprobe.exe") or path.suffix == ".dll"
            ):
                with archive.open(entry) as src, (tools / path.name).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    (notices / "README.txt").write_text(
        "FFmpeg and ffprobe run as separate programs with shared libraries.\n"
        "The FFmpeg project provides source at https://ffmpeg.org/.\n"
        "The shared LGPL build and matching source archives are identified below.\n"
        "See LICENSE.txt and the included source and build recipes for details.\n"
        "To reproduce, follow the build recipes for win64 lgpl-shared 9.1 using\n"
        "the enclosed source revision and the versions in the release.\n\n"
        f"{BINARY_URL}\n{SOURCE_URL}\n{RECIPE_URL}\n",
        encoding="utf-8",
    )


def notices():
    for name in ("numpy", "pillow", "imagecodecs", "pystray", "six", "pyinstaller"):
        package = distribution(name)
        folder = NOTICES / f"{name}-{package.version}"
        for entry in package.files:
            if "licenses" in entry.parts:
                relative = Path(*entry.parts[entry.parts.index("licenses") + 1 :])
            elif entry.name.upper().startswith(("LICENSE", "COPYING")):
                relative = Path(entry.name)
            else:
                continue
            (folder / relative).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(entry.locate(), folder / relative)
        if not folder.is_dir():
            raise FileNotFoundError(f"Missing {name} notice")
    for directory in (sys.base_prefix, sysconfig.get_path("stdlib")):
        license_file = Path(directory, "LICENSE.txt")
        if license_file.is_file():
            shutil.copyfile(license_file, NOTICES / "Python.txt")
            return
    raise FileNotFoundError("Missing Python license")


def icon():
    # Match the stacked film logo in the Mac build and browser.
    image = Image.new("RGBA", (1024, 1024))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((106, 118, 918, 930), 190, "#27140842")
    image = image.filter(ImageFilter.GaussianBlur(20))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((100, 100, 924, 924), 190, "#FBF9F6")
    draw.rounded_rectangle((204, 239, 759, 690), 46, "#a62c0a")
    draw.rounded_rectangle((272, 309, 827, 760), 54, "#FBF9F6")
    draw.rounded_rectangle((300, 337, 855, 788), 40, "#e94816")
    for x in range(332, 830, 76):
        for y in (369, 720):
            draw.rounded_rectangle((x, y, x + 36, y + 35), 6, "white")
    draw.polygon(((507, 452), (507, 671), (690, 562)), fill="white")
    image.save(
        BUILD / "Reprint.ico",
        sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)],
    )


if __name__ == "__main__":
    video_tools()
    notices()
    icon()
