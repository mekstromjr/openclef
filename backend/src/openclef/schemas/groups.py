"""Groups of people that setlists are shared with."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints

from openclef.schemas._base import _WRITE_CONFIG, _JsonUuid
from openclef.schemas.refs import GroupRef, Person

# --- Sharing: groups (openclef#63) -------------------------------------

GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class GroupRead(GroupRef):
    """A group as its members see it. Non-members never get one."""

    owner: Person
    # Everyone in the group, the owner included, by username.
    members: list[Person]


class GroupCreate(BaseModel):
    model_config = _WRITE_CONFIG

    name: GroupName


class GroupUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    name: GroupName


class GroupMemberCreate(BaseModel):
    model_config = _WRITE_CONFIG

    user_id: _JsonUuid
