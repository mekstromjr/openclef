"""Filesystem-backed storage.

Writes go through a sibling .tmp file then atomic rename, so a crash
mid-upload leaves either the previous file (if it existed) or nothing
— never a partial. Atomic rename requires temp + final on the same
filesystem; LocalStorage rejects keys that would escape `root`.

Reads stream in 64 KiB chunks (configurable) so a 100 MB PDF doesn't
materialize in memory.
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path

import aiofiles

from openclef.storage._protocol import KeyNotFoundError, StorageError, StorageMeta, temp_beside


_CHUNK_SIZE = 64 * 1024


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        # Reject absolute keys and any path that resolves outside root.
        if key.startswith("/") or ".." in key.split("/"):
            raise StorageError(f"invalid storage key: {key!r}")
        path = (self._root / key).resolve()
        if not str(path).startswith(str(self._root) + os.sep) and path != self._root:
            raise StorageError(f"invalid storage key (escapes root): {key!r}")
        return path

    async def put(self, key: str, body: AsyncIterator[bytes]) -> StorageMeta:
        final = self._resolve(key)
        final.parent.mkdir(parents=True, exist_ok=True)
        tmp = temp_beside(final)
        size = 0
        try:
            async with aiofiles.open(tmp, "wb") as f:
                async for chunk in body:
                    size += len(chunk)
                    await f.write(chunk)
            # Atomic rename: tmp → final. Same filesystem required.
            await asyncio.to_thread(os.replace, tmp, final)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return StorageMeta(key=key, size_bytes=size)

    async def get(self, key: str) -> AsyncIterator[bytes]:
        path = self._resolve(key)
        if not path.is_file():
            raise KeyNotFoundError(key)
        return self._stream(path)

    async def get_range(self, key: str, start: int, end: int) -> AsyncIterator[bytes]:
        path = self._resolve(key)
        if not path.is_file():
            raise KeyNotFoundError(key)
        return self._stream_range(path, start, end - start + 1)

    async def _stream_range(self, path: Path, start: int, length: int) -> AsyncIterator[bytes]:
        async with aiofiles.open(path, "rb") as f:
            await f.seek(start)
            while length > 0:
                chunk = await f.read(min(_CHUNK_SIZE, length))
                if not chunk:
                    break
                length -= len(chunk)
                yield chunk

    async def _stream(self, path: Path) -> AsyncIterator[bytes]:
        async with aiofiles.open(path, "rb") as f:
            while True:
                chunk = await f.read(_CHUNK_SIZE)
                if not chunk:
                    break
                yield chunk

    async def delete(self, key: str) -> None:
        path = self._resolve(key)
        try:
            await asyncio.to_thread(path.unlink)
        except FileNotFoundError:
            pass  # delete is idempotent

    async def head(self, key: str) -> StorageMeta:
        path = self._resolve(key)
        if not path.is_file():
            raise KeyNotFoundError(key)
        return StorageMeta(key=key, size_bytes=path.stat().st_size)

    async def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()

    async def ping(self) -> bool:
        try:
            return os.access(self._root, os.W_OK)
        except OSError:
            return False
