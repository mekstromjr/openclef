"""Queue a viewing-copy decision for every part that has none yet
(openclef#87): parts uploaded before copies existed, or whose job was
never queued. Safe to run again: a decided part is skipped by the job.

    python -m openclef.workers.backfill_display
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from openclef.config import get_settings
from openclef.models.library import Part
from openclef.workers.tasks import make_display_copy


async def undecided_parts() -> list[uuid.UUID]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as session:
            rows = await session.execute(
                select(Part.id).where(Part.display_storage_key.is_(None)).order_by(Part.created_at)
            )
            return list(rows.scalars())
    finally:
        await engine.dispose()


async def queue_undecided() -> int:
    parts = await undecided_parts()
    for part_id in parts:
        make_display_copy.send(str(part_id))
    return len(parts)


def main() -> None:
    print(f"queued {asyncio.run(queue_undecided())} part(s)")


if __name__ == "__main__":
    main()
