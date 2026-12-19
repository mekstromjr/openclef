"""Storage interface shared by all backends.

Methods take/return `AsyncIterator[bytes]` for streaming bodies. The
caller is responsible for choosing the key (we treat it as opaque
text); current convention from the upload router (ticket 0138):

  PDFs       → "scores/{arrangement_id}/{part_id}.pdf"
  Thumbnails → "thumbnails/{part_id}.png"
  Viewing    → "display/{part_id}.pdf" (openclef#87)
  Tracks     → "tracks/{arrangement_id}/{track_id}.{ext}" (openclef#95)

`StorageMeta` is the small descriptor returned by `head()` and `put()`.
We keep it minimal — anything more elaborate (etags, content-types) is
backend-specific and would leak abstraction.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class StorageMeta:
    key: str
    size_bytes: int


class StorageError(RuntimeError):
    """Generic storage failure. Backends translate library errors here."""


class KeyNotFoundError(StorageError):
    """Requested key doesn't exist."""


@runtime_checkable
class Storage(Protocol):
    async def put(self, key: str, body: AsyncIterator[bytes]) -> StorageMeta:
        ...

    async def get(self, key: str) -> AsyncIterator[bytes]:
        """The file's bytes. A missing key raises KeyNotFoundError here,
        before anything is returned, on every backend: routes answer 404
        from it, and a response that has started can't turn into one."""
        ...

    async def get_range(self, key: str, start: int, end: int) -> AsyncIterator[bytes]:
        """Bytes `start` to `end`, both included, for HTTP Range answers
        (audio seeking). The caller checks the range against the size.
        Raises KeyNotFoundError up front, like `get`."""
        ...

    async def delete(self, key: str) -> None:
        ...

    async def head(self, key: str) -> StorageMeta:
        ...

    async def exists(self, key: str) -> bool:
        ...

    async def ping(self) -> bool:
        """Backend reachability check used by /health. Swallows
        exceptions; returns False on any failure."""
        ...


async def prime(body: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Start a stream now and hand back the same bytes. Backends whose
    stream only fails once read (S3) use it so `get` raises up front, as
    the protocol says (openclef#100)."""
    try:
        first = await anext(body)
    except StopAsyncIteration:
        first = b""

    async def rest() -> AsyncIterator[bytes]:
        if first:
            yield first
        async for chunk in body:
            yield chunk

    return rest()


def temp_beside(final: Path) -> Path:
    """A unique name next to `final`, to write before an atomic rename, so
    two writers of one key never share a temp file. Only a name: opening
    it creates the file with the usual permissions (mkstemp's are 0600)."""
    return final.with_name(f".{final.name}.{uuid.uuid4().hex}.tmp")
