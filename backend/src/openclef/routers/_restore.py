"""Restoring a backup over HTTP: shared by Settings (a lone admin) and the
setup wizard (no accounts yet). The restore itself is services.restore."""

from __future__ import annotations

import tempfile
import uuid
from functools import cache
from pathlib import Path

import structlog
from alembic.script import ScriptDirectory
from fastapi import HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.concurrency import run_in_threadpool

import openclef
from openclef.config import get_settings
from openclef.schemas import RestoreCheck
from openclef.services.restore import RestoreRefused, restore_upload
from openclef.storage import Storage

log = structlog.get_logger()


@cache
def expected_revision() -> str:
    """The newest migration this build ships."""
    head = ScriptDirectory(str(Path(openclef.__file__).parent / "alembic")).get_current_head()
    return head or ""


# What each refusal is, to whoever asked. Problems with the archive are 422.
_REFUSED_STATUS = {
    "not_empty": 409,
    "busy": 503,
    "tools_missing": 503,
    "timed_out": 503,
    "restore_failed": 500,
}


async def _saved_upload(file: UploadFile, folder: Path) -> Path:
    """The uploaded archive on disk, refusing more than an upload may be."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    target = folder / "upload.tar"
    size = 0
    with open(target, "wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                raise HTTPException(status_code=413, detail="upload_too_large")
            out.write(chunk)
    return target


async def run_restore(
    file: UploadFile,
    db: AsyncSession,
    storage: Storage,
    *,
    allowed_user: uuid.UUID | None,
    dry_run: bool,
) -> RestoreCheck:
    """Shared by Settings (a lone admin) and the setup wizard (no accounts)."""
    with tempfile.TemporaryDirectory(prefix="openclef-upload-") as tmp:
        path = await _saved_upload(file, Path(tmp))
        try:
            checked = await restore_upload(
                path,
                db,
                storage,
                allowed_user=allowed_user,
                expected_revision=await run_in_threadpool(expected_revision),
                dry_run=dry_run,
            )
        except RestoreRefused as refused:
            log.info(
                "openclef.restore.refused",
                code=refused.code,
                detail=refused.detail,
                dry_run=dry_run,
            )
            raise HTTPException(
                status_code=_REFUSED_STATUS.get(refused.code, 422),
                detail={"code": refused.code, "message": refused.detail},
            ) from None
    if not dry_run:
        # The tables were recreated: pooled connections hold statements
        # prepared against the old ones. Start afresh.
        engine = db.bind
        await db.close()
        if isinstance(engine, AsyncEngine):
            await engine.dispose()
    return RestoreCheck(**checked.__dict__, restored=not dry_run)
