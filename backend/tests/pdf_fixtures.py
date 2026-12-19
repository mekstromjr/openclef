"""Generated PDFs for tests. Never commit real scores to this repo."""

from __future__ import annotations

import io

from pypdf import PdfWriter


def make_pdf(pages: int = 1, title: str | None = None, author: str | None = None) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    info = {}
    if title:
        info["/Title"] = title
    if author:
        info["/Author"] = author
    if info:
        writer.add_metadata(info)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def make_raw_pdf(
    pages: list[dict],
    tree: str = "",
    mediabox: tuple[float, float, float, float] = (0, 0, 612, 792),
) -> bytes:
    """A PDF written by hand, for page-tree details pypdf's writer
    normalises away. Each page is a dict with optional `extra` (more page
    dictionary entries, e.g. "/Rotate 90 /CropBox [...]"), `content` (the
    page's content stream) and `resources` (a dictionary, default empty).
    `tree` adds entries to the root Pages node, inherited by every page."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(len(pages)))
    box = " ".join(str(value) for value in mediabox)
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} /MediaBox [{box}] {tree} >>".encode()
    )
    for index, page in enumerate(pages):
        content = page.get("content", b"")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /Contents {4 + 2 * index} 0 R "
            f"/Resources {page.get('resources', '<< >>')} {page.get('extra', '')} >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out = io.BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def make_scan_pdf(dpi: int, *, mode: str = "1", inches: float = 1.0, line_px: int = 1) -> bytes:
    """A one-page scan at `dpi`: a page `inches` square holding one image.
    Pillow writes 1-bit images as CCITT G4 and grey/colour as JPEG, the
    two ways scanners store pages. The image is white with a black
    horizontal line `line_px` thick across the middle."""
    from PIL import Image, ImageDraw

    side = round(dpi * inches)
    image = Image.new("L", (side, side), 255)
    middle = side // 2
    ImageDraw.Draw(image).rectangle((0, middle, side - 1, middle + line_px - 1), fill=0)
    if mode == "1":
        image = image.convert("1", dither=Image.Dither.NONE)
    elif mode == "RGB":
        image = image.convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "PDF", resolution=dpi)
    return buffer.getvalue()
