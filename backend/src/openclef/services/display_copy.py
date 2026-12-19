"""Smaller copies of oversized scans, for viewing (openclef#87).

pdf.js decodes every image at its full size, whatever size it is drawn
at. A 1200 dpi scan page is ~136 million pixels: over a gigabyte to draw
one page, which an iPad or iPhone tab can't spare (iOS kills the tab and
Safari reloads it, over and over). The viewer gets a copy with such
images brought down to about `max_dpi`; Download keeps the original.

Only the image objects change. Pages keep their size, so notes, page
flows and half-turn splits line up the same on both files.

What is shrunk, and how:

- Images placed larger than `max_dpi` by a whole factor `k` >= 2. The
  resolution is measured against the page's long side, which can only
  under-estimate it, so nothing is shrunk that didn't need it.
- CCITT (1-bit fax) scans stay 1-bit: each k x k box becomes black when
  at least 1/k of it is ink, so a hairline one source pixel wide (a tie,
  the thin end of a slur) survives. Worked in strips, so the 8-bit copy
  never exists at full size.
- JPEG scans in grey or colour decode straight at the smaller size
  (libjpeg's draft mode) and are written back as JPEG.
- Anything else is left as it is: other encodings, masked or
  soft-masked images, images with a /Decode array, CMYK, and fax images
  over `max_pixels`. Decoding one takes the worker ~1.44 bytes a pixel
  (measured on the Messiah's 136 MP pages: ~196 MB); a worker killed for
  memory isn't an error Dramatiq can retry-limit, it gets the job back
  and is killed again.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field

import structlog
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, IndirectObject, StreamObject

log = structlog.get_logger()

# Rows per strip when bringing a 1-bit image down (times k source rows).
_STRIP_ROWS = 256
# JPEG quality for shrunk JPEG scans (Pillow's default is 75).
_JPEG_QUALITY = 85


@dataclass
class Result:
    shrunk: int = 0
    # Oversized images left at full size, by reason, for the log.
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def shrink_factor(
    width_px: int, height_px: int, page_width_pt: float, page_height_pt: float, max_dpi: int
) -> int:
    """The whole factor to divide an image by (1 = leave it). The image is
    measured against the page's long side: placed smaller than the page it
    is sharper than this, never blurrier."""
    long_side_in = max(abs(page_width_pt), abs(page_height_pt)) / 72
    if long_side_in <= 0:
        return 1
    dpi = max(width_px, height_px) / long_side_in
    return max(1, math.floor(dpi / max_dpi))


def shrink_bilevel(image: Image.Image, k: int) -> Image.Image:
    """A 1-bit image k times smaller, still 1-bit; black where at least
    1/k of the source box is ink."""
    width, height = image.size
    out = Image.new("1", (math.ceil(width / k), math.ceil(height / k)), 1)
    # Average grey of a box with exactly 1/k ink: anything at or below it
    # is black.
    black_at = 255 * (1 - 1 / k)
    lut = [0 if value <= black_at else 255 for value in range(256)]
    step = _STRIP_ROWS * k
    for top in range(0, height, step):
        strip = image.crop((0, top, width, min(height, top + step))).convert("L").reduce(k)
        out.paste(strip.point(lut).convert("1", dither=Image.Dither.NONE), (0, top // k))
    return out


def _image_streams(resources: DictionaryObject, seen: set[int]):
    """(indirect reference, stream) of every image XObject reachable from
    a resource dictionary, forms included, each once."""
    xobjects = resources.get("/XObject")
    if xobjects is None:
        return
    for ref in xobjects.get_object().values():
        if not isinstance(ref, IndirectObject) or ref.idnum in seen:
            continue
        seen.add(ref.idnum)
        stream = ref.get_object()
        subtype = stream.get("/Subtype")
        if subtype == "/Image":
            yield ref, stream
        elif subtype == "/Form" and "/Resources" in stream:
            yield from _image_streams(stream["/Resources"].get_object(), seen)


def _filters(stream: StreamObject) -> list[str]:
    value = stream.get("/Filter")
    if value is None:
        return []
    value = value.get_object()
    return [str(item) for item in value] if isinstance(value, list) else [str(value)]


def _smaller(
    stream: StreamObject, k: int, max_pixels: int, result: Result
) -> tuple[Image.Image, dict] | None:
    """The image k times smaller and how to save it, or None to leave it."""
    if any(key in stream for key in ("/SMask", "/Mask", "/Decode")) or stream.get("/ImageMask"):
        result.skip("masked")
        return None
    filters = _filters(stream)
    width, height = int(stream["/Width"]), int(stream["/Height"])
    if filters == ["/CCITTFaxDecode"]:
        if width * height > max_pixels:
            result.skip("too_large")
            return None
        # pypdf wraps the fax data in a TIFF header; Pillow decodes it.
        image = Image.open(io.BytesIO(stream.get_data()))
        image.load()
        if image.mode != "1":
            result.skip("unexpected_mode")
            return None
        return shrink_bilevel(image, k), {}
    if filters == ["/DCTDecode"]:
        image = Image.open(io.BytesIO(stream.get_data()))
        if image.mode not in ("L", "RGB"):
            result.skip("colour_space")
            return None
        target = (math.ceil(width / k), math.ceil(height / k))
        # Decode at 1/2, 1/4 or 1/8 size where the target allows. After
        # draft() the size is what decoding will really produce, read from
        # the JPEG itself (a PDF's /Width can say anything): cap that, or a
        # crafted image runs the worker out of memory (openclef#100).
        image.draft(image.mode, target)
        if image.size[0] * image.size[1] > max_pixels:
            result.skip("too_large")
            return None
        return image.resize(target, Image.Resampling.LANCZOS), {"quality": _JPEG_QUALITY}
    result.skip("encoding")
    return None


def _replace(writer: PdfWriter, ref: IndirectObject, image: Image.Image, save: dict) -> None:
    """Put `image` in place of the image object `ref` (as pypdf's own
    ImageFile.replace does, without its full-size decode first)."""
    buffer = io.BytesIO()
    image.save(buffer, "PDF", **save)
    page = PdfReader(buffer).pages[0]
    xobjects = page["/Resources"]["/XObject"]
    new = next(iter(xobjects.values())).get_object()
    writer._objects[ref.idnum - 1] = new
    new.indirect_reference = IndirectObject(ref.idnum, 0, writer)


def build_display_copy(source: str, target: str, *, max_dpi: int, max_pixels: int) -> Result:
    """Write the viewing copy of the PDF at `source` to `target` when any
    image needs shrinking. Returns what happened; `target` is written only
    when `shrunk` > 0."""
    # The scans this is for are over Pillow's decompression-bomb limit
    # (89 MP warns, twice that refuses). Uploads are size-capped already.
    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = None
    try:
        writer = PdfWriter(clone_from=source)
        result = Result()
        seen: set[int] = set()
        for page in writer.pages:
            resources = page.get("/Resources")
            if resources is None:
                continue
            box = page.mediabox
            user_unit = float(page.get("/UserUnit", 1))
            for ref, stream in _image_streams(resources.get_object(), seen):
                k = shrink_factor(
                    int(stream["/Width"]),
                    int(stream["/Height"]),
                    float(box.width) * user_unit,
                    float(box.height) * user_unit,
                    max_dpi,
                )
                if k < 2:
                    continue
                try:
                    smaller = _smaller(stream, k, max_pixels, result)
                except Exception as exc:  # a damaged image stays as it was
                    log.warning("openclef.display_copy.image_failed", error=str(exc))
                    result.skip("unreadable")
                    continue
                if smaller is not None:
                    _replace(writer, ref, *smaller)
                    result.shrunk += 1
        if result.shrunk:
            writer.compress_identical_objects()
            with open(target, "wb") as out:
                writer.write(out)
        return result
    finally:
        Image.MAX_IMAGE_PIXELS = previous
