"""Make numbered, asymmetric registration frames for print comparisons."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def border_color(number: int) -> tuple[int, int, int]:
    # Permute the 512 colors so adjacent frames have distinct, measurable edges.
    key = number * 173 % 512
    return tuple(48 + 24 * ((key >> shift) & 7) for shift in (6, 3, 0))


def generate(folder: Path, count: int = 301, *, pad_names: bool = True) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError(f"Choose a new or empty directory: {folder}")

    template = Image.new("RGB", (320, 180), "#10151e")
    draw = ImageDraw.Draw(template)
    draw.rectangle((12, 12, 307, 42), "#6ee7ff")
    draw.text((160, 27), "TOP", "#10151e", anchor="mm", font_size=24)
    draw.polygon([(14, 106), (38, 77), (38, 94), (60, 94),
                  (60, 118), (38, 118), (38, 135)], "#ffbf40")
    draw.text((38, 151), "LEFT", "#ffbf40", anchor="mm", font_size=17)
    font = ImageFont.load_default(size=88)
    # Keep the same sequence in other apps that sort names lexicographically.
    digits = len(str(count)) if pad_names else 1
    for number in range(1, count + 1):
        frame = template.copy()
        draw = ImageDraw.Draw(frame)
        draw.rectangle((0, 0, 319, 179), outline=border_color(number), width=10)
        draw.text((177, 104), str(number), "white", anchor="mm", font=font)
        frame.save(folder / f"frame_{number:0{digits}d}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--count", type=int, default=301)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")
    try:
        generate(args.folder, args.count)
    except (OSError, ValueError) as error:
        parser.error(str(error))
