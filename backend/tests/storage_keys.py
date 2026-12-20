"""Where a part's files are stored, read from the database: the API no
longer says (openclef#105), but tests check the files themselves."""

from __future__ import annotations

import uuid

from openclef.models.library import Part


async def with_keys(kit, part: dict) -> dict:
    """The part as the API gave it, plus its `storage_key` and
    `thumbnail_storage_key`."""
    async with kit.sessionmaker() as s:
        row = await s.get(Part, uuid.UUID(part["id"]))
        return {
            **part,
            "storage_key": row.storage_key,
            "thumbnail_storage_key": row.thumbnail_storage_key,
        }
