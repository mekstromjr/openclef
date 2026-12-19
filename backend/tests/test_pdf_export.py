"""Notes drawn into a part's PDF (openclef#67): placement on rotated and
cropped pages, the same shapes, colours and see-through highlighters as
the viewer, and the page's own content left alone. Checked by rendering
the result with PDFium, as a reader would show it."""

from __future__ import annotations

import io

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

from openclef.services.pdf_export import (
    ExportError,
    draw_notes,
    invert,
    page_rotation,
    page_view,
    path_operators,
    user_unit,
    viewport_transform,
)
from tests.pdf_fixtures import make_pdf, make_raw_pdf

CROP = "/CropBox [50 100 500 700]"


def dot(x: float, y: float, color: str = "black", width: float = 8, tool: str = "pen") -> dict:
    return {"tool": tool, "color": color, "width": width, "points": [x, y, x, y]}


def render(pdf: bytes, page: int = 0):
    return pdfium.PdfDocument(pdf)[page].render(scale=1).to_pil().convert("RGB")


def ink_centre(image) -> tuple[float, float]:
    """Centre of the dark pixels, in pixel units (a pixel's centre is +0.5)."""
    width, height = image.size
    dark = [
        (x, y) for y in range(height) for x in range(width) if sum(image.getpixel((x, y))) < 3 * 128
    ]
    assert dark, "no ink"
    return (
        sum(x for x, _ in dark) / len(dark) + 0.5,
        sum(y for _, y in dark) / len(dark) + 0.5,
    )


@pytest.mark.parametrize(
    "tree, extra, size",
    [
        ("", CROP, (450, 600)),
        ("/Rotate 90", CROP, (600, 450)),
        ("/Rotate 180", CROP, (450, 600)),
        ("/Rotate 270", CROP, (600, 450)),
        ("/Rotate -90", CROP, (600, 450)),
        ("", f"{CROP} /Rotate 90", (600, 450)),
        ("", "/Rotate 450", (792, 612)),
    ],
)
def test_notes_land_where_the_viewer_drew_them(tree, extra, size):
    """Rotation on the page or inherited from the page tree, and a CropBox
    that doesn't start at the origin: the dot drawn at (40, 30) in the
    viewer's coordinates is at (40, 30) of the page as shown."""
    pdf = make_raw_pdf([{"extra": extra}], tree=tree)
    image = render(draw_notes(pdf, {1: [dot(40, 30)]}))
    assert image.size == size
    x, y = ink_centre(image)
    assert abs(x - 40) < 0.6 and abs(y - 30) < 0.6


def test_a_crop_box_is_clipped_to_the_media_box():
    pdf = make_raw_pdf([{"extra": "/CropBox [-50 -50 300 400]"}])
    image = render(draw_notes(pdf, {1: [dot(40, 30)]}))
    assert image.size == (300, 400)
    x, y = ink_centre(image)
    assert abs(x - 40) < 0.6 and abs(y - 30) < 0.6


def test_a_crop_box_outside_the_media_box_is_ignored():
    page = PdfReader(io.BytesIO(make_raw_pdf([{"extra": "/CropBox [700 900 800 1000]"}]))).pages[0]
    assert page_view(page) == (0, 0, 612, 792)


@pytest.mark.parametrize("rotate, expected", [(45, 0), (-180, 180), (720, 0), (630, 270)])
def test_rotation_is_read_as_pdfjs_reads_it(rotate, expected):
    page = PdfReader(io.BytesIO(make_raw_pdf([{"extra": f"/Rotate {rotate}"}]))).pages[0]
    assert page_rotation(page) == expected


@pytest.mark.parametrize(
    "entry, expected",
    [("/UserUnit 2", 2.0), ("/UserUnit 0", 1.0), ("/UserUnit (x)", 1.0), ("", 1.0)],
)
def test_user_unit_is_read_as_pdfjs_reads_it(entry, expected):
    page = PdfReader(io.BytesIO(make_raw_pdf([{"extra": entry}]))).pages[0]
    assert user_unit(page) == expected


def test_user_unit_scales_the_viewer_coordinates():
    """pdf.js scales the page by /UserUnit: viewer point (2, 2) is one user
    space unit in from the top left."""
    a, b, c, d, e, f = invert(viewport_transform((10, 20, 110, 220), 0, 2))
    assert (a * 2 + c * 2 + e, b * 2 + d * 2 + f) == pytest.approx((11, 219))


def test_curves_have_the_viewers_shape():
    """pathData's quadratic through (10, 0) to the midpoint (10, 5), as the
    cubic of identical shape, then a line to the last point."""
    assert path_operators([0, 0, 10, 0, 10, 10]) == "0 0 m 6.6667 0 10 1.6667 10 5 c 10 10 l"
    assert path_operators([1, 2, 3, 4]) == "1 2 m 3 4 l"
    assert path_operators([1, 2]) == "1 2 m 1 2 l"


def test_line_ends_are_round():
    """A 20-wide line from (100, 100) to (200, 100): the end reaches 10
    past its last point on the line, but not into the corner."""
    line = {"tool": "pen", "color": "black", "width": 20, "points": [100, 100, 200, 100]}
    image = render(draw_notes(make_pdf(), {1: [line]}))
    assert sum(image.getpixel((94, 100))) < 3 * 128
    assert sum(image.getpixel((92, 92))) > 3 * 250


def test_colours_match_the_viewer():
    image = render(draw_notes(make_pdf(), {1: [dot(100, 100, "red", 20)]}))
    assert image.getpixel((100, 100)) == pytest.approx((0xC0, 0x26, 0x2D), abs=2)


def test_highlighters_are_see_through_and_even():
    """A highlighter over a black line still shows the line, and where one
    stroke crosses itself (100, 100) it is no darker than elsewhere."""
    line = {"tool": "pen", "color": "black", "width": 4, "points": [70, 50, 70, 150]}
    crossing = {
        "tool": "highlighter",
        "color": "yellow",
        "width": 12,
        "points": [60, 100, 140, 100, 140, 120, 100, 120, 100, 60],
    }
    image = render(draw_notes(make_pdf(), {1: [line, crossing]}))
    yellow, black = (0xF2, 0xC2, 0x00), 0x1A

    def over(base: int) -> tuple:
        return tuple(round(0.35 * channel + 0.65 * base) for channel in yellow)

    assert image.getpixel((80, 100)) == pytest.approx(over(255), abs=3)
    assert image.getpixel((100, 100)) == pytest.approx(image.getpixel((80, 100)), abs=1)
    assert image.getpixel((70, 100)) == pytest.approx(over(black), abs=3)


def test_the_pages_own_graphics_state_cannot_move_the_notes():
    """A page that scales everything and never restores it."""
    pdf = make_raw_pdf([{"content": b"2 0 0 2 0 0 cm 0.9 g 0 0 5 5 re f"}])
    x, y = ink_centre(render(draw_notes(pdf, {1: [dot(300, 400)]})))
    assert abs(x - 300) < 0.6 and abs(y - 400) < 0.6


def test_shared_resources_are_left_alone():
    """Two pages share one resource dictionary; drawing on the first must not
    add to the second's."""
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.add_blank_page(612, 792)
    shared = writer._add_object(DictionaryObject())
    for page in writer.pages:
        page[NameObject("/Resources")] = shared
    buffer = io.BytesIO()
    writer.write(buffer)
    out = PdfReader(io.BytesIO(draw_notes(buffer.getvalue(), {1: [dot(5, 5, tool="highlighter")]})))
    assert "/ExtGState" in out.pages[0]["/Resources"]
    assert "/ExtGState" not in out.pages[1]["/Resources"]


def test_an_existing_graphics_state_name_is_not_overwritten():
    resources = "<< /ExtGState << /OCNotesHighlighter << /Type /ExtGState /CA 1 >> >> >>"
    out = PdfReader(
        io.BytesIO(
            draw_notes(
                make_raw_pdf([{"resources": resources}]), {1: [dot(5, 5, tool="highlighter")]}
            )
        )
    )
    states = out.pages[0]["/Resources"]["/ExtGState"]
    assert states["/OCNotesHighlighter"]["/CA"] == 1
    assert states["/OCNotesHighlighter_"]["/CA"] == pytest.approx(0.35)


def test_pages_without_notes_or_past_the_end_are_unchanged():
    pdf = make_pdf(pages=2)
    out = PdfReader(io.BytesIO(draw_notes(pdf, {2: [], 5: [dot(5, 5)]})))
    assert len(out.pages) == 2
    for page in out.pages:
        assert "/Contents" not in page


def test_a_damaged_or_locked_pdf_is_refused():
    with pytest.raises(ExportError):
        draw_notes(b"%PDF-1.7\nnot really", {1: [dot(5, 5)]})
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf())))
    writer.encrypt(user_password="secret", owner_password="secret")
    locked = io.BytesIO()
    writer.write(locked)
    with pytest.raises(ExportError):
        draw_notes(locked.getvalue(), {1: [dot(5, 5)]})


def test_an_owner_password_alone_does_not_stop_the_export():
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf())))
    writer.encrypt(user_password="", owner_password="owner-only")
    pdf = io.BytesIO()
    writer.write(pdf)
    x, y = ink_centre(render(draw_notes(pdf.getvalue(), {1: [dot(40, 30)]})))
    assert abs(x - 40) < 0.6 and abs(y - 30) < 0.6


def test_a_page_drawn_in_several_streams_keeps_all_of_them():
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    streams = []
    for text in (b"0 g 10 10 20 20 re f", b"0 g 500 500 20 20 re f"):
        stream = DecodedStreamObject()
        stream.set_data(text)
        streams.append(writer._add_object(stream))
    page[NameObject("/Contents")] = ArrayObject(streams)
    pdf = io.BytesIO()
    writer.write(pdf)
    image = render(draw_notes(pdf.getvalue(), {1: [dot(300, 300)]}))
    # The squares, in the rendered page's top-left coordinates, and the dot.
    for x, y in ((20, 772), (510, 282), (300, 300)):
        assert sum(image.getpixel((x, y))) < 3 * 128, (x, y)
