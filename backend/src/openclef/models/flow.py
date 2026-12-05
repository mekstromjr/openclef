"""Page flows (openclef#86): a person's own play order for a part.

The order is a list of page ranges, `[[1, 4], [1, 2], [5, 8]]` for a D.C.
al Coda: next page follows it instead of counting up. One per person per
part, like private notes; nobody else sees or uses it.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from openclef.db import Base
from openclef.models._types import utcnow_aware


class PartFlow(Base):
    __tablename__ = "part_flows"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    part_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("parts.id", ondelete="CASCADE"), primary_key=True
    )
    # [[first, last], ...], 1-based and inclusive, first <= last.
    segments: Mapped[list] = mapped_column(JSONB(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=utcnow_aware(), onupdate=utcnow_aware(), nullable=False
    )
