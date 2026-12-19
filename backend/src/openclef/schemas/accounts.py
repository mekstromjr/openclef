"""Deleting an account: the plan and the choices."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from openclef.schemas._base import _WRITE_CONFIG, _JsonUuid
from openclef.schemas.refs import Person

# --- Deleting an account (openclef#65) ----------------------------------


class DeletionSetlist(BaseModel):
    """A setlist shared with someone: it moves to a new owner. Setlists
    nobody else holds go with the account."""

    id: uuid.UUID
    name: str
    suggested_owner: Person


class DeletionGroup(BaseModel):
    """A group with other members. It moves to one of them."""

    id: uuid.UUID
    name: str
    members: list[Person]
    suggested_owner: Person


class DeletionCounts(BaseModel):
    """What nobody else holds, so goes with the account. `arrangements` is
    always 0: pieces stay in the shared library (openclef#85)."""

    arrangements: int = 0
    setlists: int
    groups: int


class DeletionPlan(BaseModel):
    user: Person
    setlists: list[DeletionSetlist]
    groups: list[DeletionGroup]
    deleted: DeletionCounts
    # How many pieces the account added: they stay, with no "added by".
    pieces_kept: int = 0


class UserDeletion(BaseModel):
    """New owners chosen in the delete dialog, item id to user id. Anything
    left out that someone else holds goes to its suggested owner.
    `arrangements` is accepted and ignored (dialogs from before
    openclef#85 still send it)."""

    model_config = _WRITE_CONFIG

    arrangements: dict[_JsonUuid, _JsonUuid] = Field(default_factory=dict)
    setlists: dict[_JsonUuid, _JsonUuid] = Field(default_factory=dict)
    groups: dict[_JsonUuid, _JsonUuid] = Field(default_factory=dict)
