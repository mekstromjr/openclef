"""Pencil markings over a part."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from openclef.models.enums import AnnotationVisibility

# --- Annotation -------------------------------------------------------
#
# A layer is one user's markings on one page of a part, private or
# general (openclef#59). Strokes are stored in page units: PDF points at
# scale 1, the page's own coordinates, so they land in the same place at
# any screen size. Points are a flat [x0, y0, x1, y1, ...] list.

# The largest page PDF allows is 14 400 units on a side (200 inches,
# ISO 32000-1 annex C), so no point on a page lies outside it.
ANNOTATION_MAX_COORDINATE = 14_400.0
# An Apple Pencil reports up to 240 points a second. 4 800 points is 20
# seconds of unbroken drawing, far longer than any one stroke of a
# fingering or a slur; the client also thins points out before saving.
ANNOTATION_MAX_POINTS_PER_STROKE = 4_800
# A bound so one page can't hold an unbounded amount of data. Measured
# against a generated, densely marked page (scripted strokes, not drawn by
# hand): a fingering over all 192 notes of a twelve-system page, 48 slurs
# and 6 highlights came to 246 strokes, at most 16 points each after the
# client thins them, 37 KB. This is about 8x that.
ANNOTATION_MAX_STROKES_PER_LAYER = 2_000
ANNOTATION_MAX_WIDTH = 100.0
# Revisions are history, kept so earlier versions of a page can be
# recovered (undo in the app is in memory, per session). Older ones are
# deleted on save so history can't grow without bound.
ANNOTATION_REVISIONS_KEPT = 50

AnnotationTool = Literal["pen", "highlighter"]
AnnotationColor = Literal["black", "red", "blue", "green", "yellow", "pink"]


class Stroke(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: AnnotationTool
    color: AnnotationColor
    width: float = Field(gt=0, le=ANNOTATION_MAX_WIDTH)
    points: list[float] = Field(min_length=2, max_length=ANNOTATION_MAX_POINTS_PER_STROKE * 2)

    @field_validator("points")
    @classmethod
    def _on_the_page(cls, points: list[float]) -> list[float]:
        if len(points) % 2:
            raise ValueError("points must be x, y pairs")
        if any(not (0.0 <= value <= ANNOTATION_MAX_COORDINATE) for value in points):
            raise ValueError("point outside the page")
        return points


class AnnotationLayerWrite(BaseModel):
    """Replace one layer's strokes. `parent_revision_id` is the revision
    the client loaded (null for a page it has never saved): if the layer
    has moved on since, the save is refused with 409."""

    model_config = ConfigDict(extra="forbid")

    parent_revision_id: uuid.UUID | None
    strokes: list[Stroke] = Field(max_length=ANNOTATION_MAX_STROKES_PER_LAYER)


class AnnotationLayerRead(BaseModel):
    id: uuid.UUID
    page_number: int
    visibility: AnnotationVisibility
    author_id: uuid.UUID
    author_username: str
    # The current user's own layer, which they can change.
    mine: bool
    revision_id: uuid.UUID | None
    strokes: list[Stroke]
    updated_at: datetime
