"""Render page 1 of each PDF as the provider would see it.

    render_pages.py <out_dir> <pdf> [<pdf> ...] [--dpi 200] [--mode gray|bilevel]
                    [--max-long-edge 3500] [--crop 0.4]

Writes ``<stem>@<dpi>.png`` and, unless --crop 0, ``<stem>@<dpi>-top<crop>.png``
for every PDF, and prints the size and the dpi actually achieved.

A page's MediaBox is not trustworthy: a MuseScore export in the measured set
declared 9921x14031 pt, which at 200 dpi is 1.07 gigapixels and makes PIL refuse
the image as a decompression bomb. The render is therefore capped by
--max-long-edge and the achieved dpi is reported, so a capped page is visible in
the output rather than silently downsampled.

Requires pypdfium2 and Pillow (both backend dependencies).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image

# Pillow's own guard is what fires on an untrustworthy MediaBox; the long-edge
# cap below is the real limit, so the guard is turned off deliberately.
Image.MAX_IMAGE_PIXELS = None


def render_page_one(pdf: Path, dpi: int, mode: str, max_long_edge: int) -> tuple[Image.Image, int]:
    """Page 1 of ``pdf`` at ``dpi``, or smaller if the cap binds. -> (image, dpi)."""
    document = pdfium.PdfDocument(str(pdf))
    try:
        page = document[0]
        width_pt, height_pt = page.get_size()
        scale = min(dpi / 72, max_long_edge / max(width_pt, height_pt))
        image = page.render(scale=scale).to_pil()
    finally:
        document.close()
    if mode == "bilevel":
        # Mid-grey threshold held as 1-bit: what a B&W document scanner produces.
        image = image.convert("L").point(lambda pixel: 255 if pixel > 128 else 0).convert("1")
    else:
        image = image.convert("L")
    return image, round(scale * 72)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("pdfs", nargs="+", type=Path)
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--mode", choices=["gray", "bilevel"], default="gray")
    parser.add_argument("--max-long-edge", type=int, default=3500)
    parser.add_argument(
        "--crop", type=float, default=0.4, help="top fraction to also save (0 disables)"
    )
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for pdf in args.pdfs:
        image, achieved = render_page_one(pdf, args.dpi, args.mode, args.max_long_edge)
        stem = pdf.stem[:60].replace(" ", "_")
        full = args.out_dir / f"{stem}@{args.dpi}.png"
        image.save(full)
        cropped = ""
        if args.crop:
            top = image.crop((0, 0, image.width, int(image.height * args.crop)))
            top.save(args.out_dir / f"{stem}@{args.dpi}-top{int(args.crop * 100)}.png")
            cropped = " + crop"
        print(
            f"{stem:44} {image.width}x{image.height}  {achieved} dpi"
            f"  {full.stat().st_size // 1024} KiB{cropped}"
        )


if __name__ == "__main__":
    main()
