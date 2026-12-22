"""Stack page images into one contact sheet, for reading and transcribing by eye.

    contact_sheet.py <out.png> <width> <image> [<image> ...]

Ground truth has to be written by looking at the pages, and one tall sheet of
scaled crops is quicker to read than twenty separate files. Keep the sheet's
aspect ratio sane (a dozen pages at 900 px is already 5000 px tall), or read it
in batches.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None

GAP = 12
LABEL_HEIGHT = 26


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("width", type=int, help="tile width in pixels")
    parser.add_argument("images", nargs="+", type=Path)
    args = parser.parse_args()

    tiles = []
    for image_path in args.images:
        image = Image.open(image_path).convert("L")
        scale = args.width / image.width
        tiles.append(
            (image_path.stem, image.resize((args.width, max(1, int(image.height * scale)))))
        )

    height = sum(tile.height + LABEL_HEIGHT + GAP for _, tile in tiles) + GAP
    sheet = Image.new("L", (args.width + 2 * GAP, height), 255)
    draw = ImageDraw.Draw(sheet)
    y = GAP
    for stem, tile in tiles:
        draw.text((GAP, y), stem, fill=0)
        y += LABEL_HEIGHT
        sheet.paste(tile, (GAP, y))
        y += tile.height + GAP
    sheet.save(args.out)
    print(f"{args.out} {sheet.width}x{sheet.height}")


if __name__ == "__main__":
    main()
