"""Page flows: the order a part's pages play in."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from openclef.schemas._base import _WRITE_CONFIG

# --- Page flows (openclef#86) ---------------------------------------------

# A page range, 1-based and inclusive: [first, last].
PageRange = Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=2, max_length=2)]


class PartFlowWrite(BaseModel):
    """Your play order for a part, as page ranges. [] goes back to page
    order. Up to 200 ranges: room for a long piece with many repeats."""

    model_config = _WRITE_CONFIG

    segments: list[PageRange] = Field(max_length=200)


class PartFlowSwitch(BaseModel):
    """Turn your flow off (page order) or on again (openclef#88)."""

    model_config = _WRITE_CONFIG

    enabled: bool


class PartFlowRead(BaseModel):
    segments: list[list[int]]
    # True with no flow: nothing is switched off.
    enabled: bool = True
    updated_at: datetime | None
