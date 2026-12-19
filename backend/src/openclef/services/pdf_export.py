"""Draw notes into a part's PDF (openclef#67).

The strokes become part of each page's content, not PDF annotations, so
they print and look the same in every reader.

Strokes are stored in the coordinates of the page as the viewer shows it:
pdf.js's viewport at scale 1, which already applies the page's /Rotate,
its CropBox and its UserUnit, with the origin at the top left. Each page's
strokes are drawn under the inverse of that viewport transform, so the
points themselves are written unchanged and land where the viewer drew
them on a rotated or cropped page too.

They are drawn as the viewer draws them (AnnotationOverlay.svelte, and
pathData in lib/annotations/strokes.ts): the same colours, round caps and
joins, the same curves (each quadratic as the cubic of identical shape),
and highlighters at the same opacity.

Pure, synchronous functions: callers run them in a thread.
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Mapping, Sequence

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.errors import PdfReadError
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
)

Matrix = tuple[float, float, float, float, float, float]

# Kept in step with COLORS in lib/annotations/strokes.ts.
COLORS: dict[str, str] = {
    "black": "#1a1a1a",
    "red": "#c0262d",
    "blue": "#1f5fbf",
    "green": "#1e8a4c",
    "yellow": "#f2c200",
    "pink": "#e0569b",
}
# The overlay's highlighter opacity (AnnotationOverlay.svelte).
HIGHLIGHTER_OPACITY = 0.35


class ExportError(ValueError):
    """The stored PDF can't be read or written (damaged or encrypted)."""


def _number(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _box(values: Iterable[float]) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = (float(value) for value in values)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def page_view(page: PageObject) -> tuple[float, float, float, float]:
    """The part of the page that is shown, as pdf.js computes it (Page.view):
    the CropBox clipped to the MediaBox, or the MediaBox when they don't
    overlap."""
    media = _box(page.mediabox)
    crop = _box(page.cropbox)
    box = (
        max(crop[0], media[0]),
        max(crop[1], media[1]),
        min(crop[2], media[2]),
        min(crop[3], media[3]),
    )
    if box[2] - box[0] > 0 and box[3] - box[1] > 0:
        return box
    return media


def page_rotation(page: PageObject) -> int:
    """/Rotate as pdf.js reads it (Page.rotate): not a multiple of 90 means
    0, otherwise taken into 0..270. pypdf copies inherited values onto the
    page when it reads the page tree."""
    rotate = page.get("/Rotate", 0)
    rotate = int(rotate.get_object()) if hasattr(rotate, "get_object") else int(rotate)
    return 0 if rotate % 90 else rotate % 360


def user_unit(page: PageObject) -> float:
    """/UserUnit as pdf.js reads it: a positive number, otherwise 1."""
    value = page.get("/UserUnit")
    try:
        unit = float(value.get_object() if hasattr(value, "get_object") else value)
    except (TypeError, ValueError):
        return 1.0
    return unit if unit > 0 else 1.0


def viewport_transform(view: Sequence[float], rotation: int, unit: float) -> Matrix:
    """pdf.js's PageViewport transform at scale 1: PDF user space to the
    viewer's page coordinates (origin top left, y down)."""
    a, b, c, d = {0: (1, 0, 0, -1), 90: (0, 1, 1, 0), 180: (-1, 0, 0, 1), 270: (0, -1, -1, 0)}[
        rotation
    ]
    scale = unit
    center_x = (view[2] + view[0]) / 2
    center_y = (view[3] + view[1]) / 2
    if a == 0:
        offset_x = abs(center_y - view[1]) * scale
        offset_y = abs(center_x - view[0]) * scale
    else:
        offset_x = abs(center_x - view[0]) * scale
        offset_y = abs(center_y - view[1]) * scale
    return (
        a * scale,
        b * scale,
        c * scale,
        d * scale,
        offset_x - a * scale * center_x - c * scale * center_y,
        offset_y - b * scale * center_x - d * scale * center_y,
    )


def invert(matrix: Matrix) -> Matrix:
    a, b, c, d, e, f = matrix
    det = a * d - b * c
    return (d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det)


def path_operators(points: Sequence[float]) -> str:
    """The stroke's path, as pathData draws it: a quadratic through each
    inner point to the midpoint of the next segment, written as the cubic
    of identical shape (control points two thirds of the way to it)."""
    count = len(points) // 2
    at = [(points[2 * index], points[2 * index + 1]) for index in range(count)]
    ops = [f"{_number(at[0][0])} {_number(at[0][1])} m"]
    # One or two points: no curves, just the line (a dot for one point).
    current = at[0]
    for index in range(1, count - 1):
        control = at[index]
        end = ((at[index][0] + at[index + 1][0]) / 2, (at[index][1] + at[index + 1][1]) / 2)
        first = (
            current[0] + 2 / 3 * (control[0] - current[0]),
            current[1] + 2 / 3 * (control[1] - current[1]),
        )
        second = (end[0] + 2 / 3 * (control[0] - end[0]), end[1] + 2 / 3 * (control[1] - end[1]))
        ops.append(" ".join(_number(value) for value in (*first, *second, *end)) + " c")
        current = end
    ops.append(f"{_number(at[-1][0])} {_number(at[-1][1])} l")
    return " ".join(ops)


def _rgb(color: str) -> str:
    hex_value = COLORS[color].lstrip("#")
    return " ".join(_number(int(hex_value[i : i + 2], 16) / 255) for i in (0, 2, 4))


def strokes_content(strokes: Iterable[Mapping], transform: Matrix, highlighter_state: str) -> str:
    """Content-stream operators for `strokes`, in the viewer's coordinates
    under `transform`'s inverse. Balanced (q ... Q)."""
    lines = ["q", " ".join(_number(value) for value in invert(transform)) + " cm", "1 J 1 j"]
    for stroke in strokes:
        if len(stroke["points"]) < 2:
            continue
        paint = f"{_rgb(stroke['color'])} RG {_number(stroke['width'])} w {path_operators(stroke['points'])} S"
        if stroke["tool"] == "highlighter":
            paint = f"q /{highlighter_state} gs {paint} Q"
        lines.append(paint)
    lines.append("Q")
    return "\n".join(lines) + "\n"


def _stream(writer: PdfWriter, text: str):
    stream = DecodedStreamObject()
    stream.set_data(text.encode("latin-1"))
    return writer._add_object(stream)


def _highlighter_state(writer: PdfWriter, page: PageObject) -> str:
    """Name of an ExtGState with the highlighter's opacity, added to a copy
    of the page's resources (they may be shared with other pages)."""
    resources = page.get("/Resources")
    resources = (
        DictionaryObject(resources.get_object()) if resources is not None else DictionaryObject()
    )
    states = resources.get("/ExtGState")
    states = DictionaryObject(states.get_object()) if states is not None else DictionaryObject()
    name = "OCNotesHighlighter"
    while NameObject(f"/{name}") in states:
        name += "_"
    states[NameObject(f"/{name}")] = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/ExtGState"),
                NameObject("/CA"): FloatObject(HIGHLIGHTER_OPACITY),
                NameObject("/BM"): NameObject("/Normal"),
            }
        )
    )
    resources[NameObject("/ExtGState")] = states
    page[NameObject("/Resources")] = resources
    return name


def _append(writer: PdfWriter, page: PageObject, text: str) -> None:
    """Draw `text` over the page. The page's own content is wrapped in
    q ... Q so a graphics state it leaves changed can't move the notes."""
    contents = page.get("/Contents")
    resolved = contents.get_object() if contents is not None else None
    if resolved is None:
        original: list = []
    elif isinstance(resolved, ArrayObject):
        original = list(resolved)
    else:
        original = [contents]
    page[NameObject("/Contents")] = ArrayObject(
        [_stream(writer, "q\n"), *original, _stream(writer, "Q\n" + text)]
    )


def draw_notes(pdf: bytes, strokes_by_page: Mapping[int, Sequence[Mapping]]) -> bytes:
    """`pdf` with the strokes drawn in. Pages are numbered from 1; strokes
    on each page are drawn in the order given (later ones on top)."""
    try:
        reader = PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExportError("encrypted")
        writer = PdfWriter(clone_from=reader)
        for number, strokes in strokes_by_page.items():
            if not strokes or not 1 <= number <= len(writer.pages):
                continue
            page = writer.pages[number - 1]
            transform = viewport_transform(page_view(page), page_rotation(page), user_unit(page))
            state = _highlighter_state(writer, page)
            _append(writer, page, strokes_content(strokes, transform, state))
        out = io.BytesIO()
        writer.write(out)
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, ExportError):
            raise
        raise ExportError(str(exc)) from exc
    return out.getvalue()
