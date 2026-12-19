"""Shared configuration for the schema modules."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import ConfigDict, Field

_READ_CONFIG = ConfigDict(from_attributes=True)
_WRITE_CONFIG = ConfigDict(extra="forbid", strict=True)

# Request bodies arrive as JSON, where ids, timestamps and enum values are
# strings, and FastAPI validates the parsed body as Python data, where strict
# mode refuses those strings. These fields opt out of it; everything else
# stays strict (no "1" for 1, no 1 for "1"). tests/test_schemas.py checks
# that every such field in a strict model is marked.
_LAX = Field(strict=False)
_JsonUuid = Annotated[uuid.UUID, _LAX]
_JsonDatetime = Annotated[datetime, _LAX]
