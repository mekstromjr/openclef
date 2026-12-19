"""How you have access to a setlist, and share requests."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel

from openclef.models.enums import SharePermission
from openclef.schemas._base import _LAX, _WRITE_CONFIG, _JsonUuid
from openclef.schemas.refs import Person

# --- How you have access, and share requests (openclef#84) -------------


class AccessReason(BaseModel):
    """One way the viewer reaches a setlist: `owner`, `direct`, or `group`
    (named). `permission` for shares."""

    kind: Literal["owner", "group", "direct"]
    id: uuid.UUID | None = None
    name: str | None = None
    permission: SharePermission | None = None


class AccessInfo(BaseModel):
    owner: "Person"
    reasons: list[AccessReason]


class ShareRequestCreate(BaseModel):
    """Ask a setlist's owner to share it with one person."""

    model_config = _WRITE_CONFIG

    setlist_id: _JsonUuid
    user_id: _JsonUuid


class ShareRequestRead(BaseModel):
    id: uuid.UUID
    requester: "Person"
    target: "Person"
    created_at: datetime


class ShareRequestApprove(BaseModel):
    model_config = _WRITE_CONFIG

    # Setlists only: what the person gets.
    permission: Annotated[SharePermission, _LAX] = SharePermission.VIEW
