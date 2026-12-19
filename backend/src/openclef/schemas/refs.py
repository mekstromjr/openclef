"""Small id-and-name references to people, groups and setlists, used
across resources. They import nothing else from this package, so every
other module can use them."""

from __future__ import annotations

import uuid

from pydantic import BaseModel

# --- References -------------------------------------------------------


class Person(BaseModel):
    """Another account, as anyone signed in may see it: no email or role."""

    id: uuid.UUID
    username: str


class GroupRef(BaseModel):
    id: uuid.UUID
    name: str


class SetlistRef(BaseModel):
    id: uuid.UUID
    name: str
