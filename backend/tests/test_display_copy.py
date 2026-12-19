"""Viewing copies of oversized scans (openclef#87): the pure rewrite."""

from __future__ import annotations

import io

from PIL import Image
from pypdf import PdfReader

from openclef.services.display_copy import (
    _filters,
    build_display_copy,
    shrink_bilevel,
    shrink_factor,
)
from tests.pdf_fixtures import make_pdf, make_scan_pdf


def test_shrink_factor_is_whole_and_only_past_twice_the_limit():
    letter = (612, 792)  # 11 in long side
    assert shrink_factor(13200, 10200, *letter, 300) == 4  # 1200 dpi
    assert shrink_factor(6600, 5100, *letter, 300) == 2  # 600 dpi
    assert shrink_factor(4400, 3400, *letter, 300) == 1  # 400 dpi: left
    assert shrink_factor(3300, 2550, *letter, 300) == 1
    # Measured against the long side whichever way the image is turned.
    assert shrink_factor(10200, 13200, 792, 612, 300) == 4
    assert shrink_factor(100, 100, 0, 0, 300) == 1


def _bilevel(rows: list[str]) -> Image.Image:
    """'#' ink, '.' paper."""
    image = Image.new("1", (len(rows[0]), len(rows)), 1)
    for y, row in enumerate(rows):
        for x, cell in enumerate(row):
            if cell == "#":
                image.putpixel((x, y), 0)
    return image


def test_a_one_pixel_hairline_survives_but_a_lone_speck_does_not():
    rows = ["........"] * 8
    rows[5] = "########"  # one-pixel line through the second row of boxes
    rows[1] = ".#......"  # a speck: 1/16 of its box
    small = shrink_bilevel(_bilevel(rows), 4)
    assert small.mode == "1" and small.size == (2, 2)
    assert [small.getpixel((x, 0)) for x in range(2)] == [255, 255]
    assert [small.getpixel((x, 1)) for x in range(2)] == [0, 0]


def test_sizes_round_up_and_strips_join():
    # Taller than one strip (256 * k rows) so the paste offsets matter.
    image = Image.new("1", (10, 1030), 1)
    for x in range(10):
        image.putpixel((x, 1025), 0)  # in the second strip of k=2... and third of k=4
    small = shrink_bilevel(image, 4)
    assert small.size == (3, 258)
    assert small.getpixel((0, 1025 // 4)) == 0
    assert sum(1 for y in range(258) if small.getpixel((0, y)) == 0) == 1


def _only_image(pdf: bytes):
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    return page, next(iter(page["/Resources"]["/XObject"].values())).get_object()


def test_a_1200_dpi_fax_scan_comes_down_to_300_and_stays_1_bit(tmp_path):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    source.write_bytes(make_scan_pdf(1200))
    result = build_display_copy(str(source), str(target), max_dpi=300, max_pixels=10**9)
    assert result.shrunk == 1 and result.skipped == {}
    before, _ = _only_image(source.read_bytes())
    after, image = _only_image(target.read_bytes())
    assert (image["/Width"], image["/Height"]) == (300, 300)
    assert image["/BitsPerComponent"] == 1
    assert _filters(image) == ["/CCITTFaxDecode"]
    # Same page: notes and flows line up on both files.
    assert after.mediabox == before.mediabox
    # The one-pixel line is still there.
    decoded = Image.open(io.BytesIO(image.get_data()))
    assert decoded.getpixel((150, 150)) == 0
    assert target.stat().st_size < source.stat().st_size


def test_a_jpeg_scan_comes_down_as_jpeg(tmp_path):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    source.write_bytes(make_scan_pdf(1200, mode="RGB", line_px=8))
    result = build_display_copy(str(source), str(target), max_dpi=300, max_pixels=10**9)
    assert result.shrunk == 1
    _, image = _only_image(target.read_bytes())
    assert (image["/Width"], image["/Height"]) == (300, 300)
    assert _filters(image) == ["/DCTDecode"]


def test_a_600_dpi_scan_halves(tmp_path):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    source.write_bytes(make_scan_pdf(600, mode="L", line_px=4))
    assert build_display_copy(str(source), str(target), max_dpi=300, max_pixels=10**9).shrunk == 1
    _, image = _only_image(target.read_bytes())
    assert image["/Width"] == 300


def test_nothing_to_shrink_writes_nothing(tmp_path):
    for name, pdf in (("plain", make_pdf(pages=2)), ("scan", make_scan_pdf(400))):
        source, target = tmp_path / f"{name}.pdf", tmp_path / f"{name}-out.pdf"
        source.write_bytes(pdf)
        assert (
            build_display_copy(str(source), str(target), max_dpi=300, max_pixels=10**9).shrunk == 0
        )
        assert not target.exists()


def test_masked_images_are_left(tmp_path):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    pdf = make_scan_pdf(1200)
    # Give the image a /Decode array: inverting it is pdf.js's job, so it
    # stays as it is.
    source.write_bytes(pdf.replace(b"/BitsPerComponent 1", b"/BitsPerComponent 1 /Decode [1 0]", 1))
    result = build_display_copy(str(source), str(target), max_dpi=300, max_pixels=10**9)
    assert result.shrunk == 0 and result.skipped == {"masked": 1}
    assert not target.exists()


def test_the_pixel_limit_is_put_back(tmp_path):
    before = Image.MAX_IMAGE_PIXELS
    source = tmp_path / "in.pdf"
    source.write_bytes(make_scan_pdf(1200))
    build_display_copy(str(source), str(tmp_path / "out.pdf"), max_dpi=300, max_pixels=10**9)
    assert before == Image.MAX_IMAGE_PIXELS


def test_a_fax_image_past_the_worker_budget_is_left(tmp_path):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    source.write_bytes(make_scan_pdf(1200))  # 1200 x 1200 px
    result = build_display_copy(str(source), str(target), max_dpi=300, max_pixels=1200 * 1200 - 1)
    assert result.shrunk == 0 and result.skipped == {"too_large": 1}
    assert not target.exists()
    assert (
        build_display_copy(str(source), str(target), max_dpi=300, max_pixels=1200 * 1200).shrunk
        == 1
    )


def test_a_jpeg_is_capped_by_the_size_it_really_decodes_at(tmp_path):
    # openclef#100: the JPEG branch had no cap. A 1200 x 1200 px JPEG
    # shrinking 4x decodes at 1/4 (300 x 300 = 90,000 px) thanks to
    # draft(): that, not the full size, is what the budget measures.
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    source.write_bytes(make_scan_pdf(1200, mode="RGB", line_px=8))
    result = build_display_copy(str(source), str(target), max_dpi=300, max_pixels=300 * 300 - 1)
    assert result.shrunk == 0 and result.skipped == {"too_large": 1}
    assert not target.exists()
    assert (
        build_display_copy(str(source), str(target), max_dpi=300, max_pixels=300 * 300).shrunk == 1
    )
