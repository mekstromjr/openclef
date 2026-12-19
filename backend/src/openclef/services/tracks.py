"""Practice track files: what they are, checking an upload, and byte
ranges for playback (openclef#95).

The format comes from the file's first bytes, never from its name or the
browser's Content-Type, and the file is served with the type that goes
with it. Starlette has already spooled the upload to a temp file, so the
check reads it from there in one pass (size cap and SHA-256 together),
as the PDF upload does.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from fastapi import UploadFile

from openclef.models.track import TrackFormat

MEDIA_TYPES: dict[TrackFormat, str] = {
    TrackFormat.MP3: "audio/mpeg",
    TrackFormat.M4A: "audio/mp4",
    TrackFormat.OGG: "audio/ogg",
    TrackFormat.WAV: "audio/wav",
    TrackFormat.FLAC: "audio/flac",
    TrackFormat.MIDI: "audio/midi",
}

EXTENSIONS: dict[TrackFormat, str] = {
    TrackFormat.MP3: "mp3",
    TrackFormat.M4A: "m4a",
    TrackFormat.OGG: "ogg",
    TrackFormat.WAV: "wav",
    TrackFormat.FLAC: "flac",
    TrackFormat.MIDI: "mid",
}

# Enough for every signature below.
HEAD_BYTES = 12


class NotATrackError(ValueError):
    """The bytes aren't a format a track may be."""


class TrackTooLargeError(ValueError):
    """Upload exceeds the configured cap."""


def _mpeg_frame(head: bytes) -> bool:
    """An MPEG audio frame header (an MP3 without an ID3 tag): 11 sync
    bits, then a version, layer, bitrate and sample rate that exist."""
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE0 != 0xE0:
        return False
    version = (head[1] >> 3) & 0b11
    layer = (head[1] >> 1) & 0b11
    bitrate = head[2] >> 4
    sample_rate = (head[2] >> 2) & 0b11
    # 01 is a reserved version; layer 00 is AAC in ADTS, not MPEG audio.
    return (
        version != 0b01
        and layer != 0b00
        and bitrate not in (0b0000, 0b1111)
        and sample_rate != 0b11
    )


def sniff(head: bytes) -> TrackFormat:
    """The format of a file starting with `head`. Raises NotATrackError."""
    if head.startswith(b"MThd"):
        return TrackFormat.MIDI
    if head.startswith(b"fLaC"):
        return TrackFormat.FLAC
    if head.startswith(b"OggS"):
        return TrackFormat.OGG
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return TrackFormat.WAV
    if head[4:8] == b"ftyp":
        return TrackFormat.M4A
    if head.startswith(b"ID3") or _mpeg_frame(head):
        return TrackFormat.MP3
    raise NotATrackError("not an audio or MIDI file")


@dataclass(frozen=True)
class CheckedTrack:
    format: TrackFormat
    size_bytes: int
    sha256: str


async def check_track(file: UploadFile, *, max_bytes: int, chunk_bytes: int) -> CheckedTrack:
    """Format, size and hash of an upload. Raises NotATrackError or
    TrackTooLargeError."""
    await file.seek(0)
    digest = hashlib.sha256()
    size = 0
    head = b""
    while chunk := await file.read(chunk_bytes):
        if len(head) < HEAD_BYTES:
            head += chunk[: HEAD_BYTES - len(head)]
        size += len(chunk)
        if size > max_bytes:
            raise TrackTooLargeError(f"upload exceeds {max_bytes} bytes")
        digest.update(chunk)
    if not head:
        raise NotATrackError("empty file")
    return CheckedTrack(format=sniff(head), size_bytes=size, sha256=digest.hexdigest())


def track_key(arrangement_id: object, track_id: object, fmt: TrackFormat) -> str:
    return f"tracks/{arrangement_id}/{track_id}.{EXTENSIONS[fmt]}"


class RangeNotSatisfiable(ValueError):
    """The Range header names no byte of the file (HTTP 416)."""


_RANGE = re.compile(r"^\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)\s*$")


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """The inclusive (start, end) a Range header asks for, or None for the
    whole file. Only one range is answered: a header asking for several,
    or one we can't read, gets the whole file, which RFC 9110 allows.
    Raises RangeNotSatisfiable when the range starts past the end."""
    if not header:
        return None
    match = _RANGE.match(header)
    if match is None:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if not first:  # the final `last` bytes
        suffix = int(last)
        if suffix == 0 or size == 0:
            raise RangeNotSatisfiable(header)
        return max(0, size - suffix), size - 1
    start = int(first)
    end = int(last) if last else size - 1
    if start >= size:
        raise RangeNotSatisfiable(header)
    if end < start:
        return None  # invalid: ignored, so the whole file
    return start, min(end, size - 1)


__all__ = [
    "MEDIA_TYPES",
    "CheckedTrack",
    "NotATrackError",
    "RangeNotSatisfiable",
    "TrackTooLargeError",
    "byte_range",
    "check_track",
    "sniff",
    "track_key",
]
