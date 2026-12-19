"""Practice tracks (openclef#95): what may be uploaded, how the file is
served (byte ranges, for Safari), who sees a track while its part or
piece is deleted, Recently deleted, and that every way a track is erased
erases its file.

The audio here is generated: a tenth of a second of silence and a
one-note MIDI file. Nothing real is committed to the (public) repo.
"""

from __future__ import annotations

import io
import uuid
import wave
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from openclef.main import LIMITED_UPLOADS
from openclef.models.enums import UserRole
from openclef.models.track import Track
from openclef.services.backup import manifest
from openclef.services.tracks import NotATrackError, RangeNotSatisfiable, byte_range, sniff
from tests.factories import purge_after_retention
from tests.routes import api_routes
from tests.test_routers_setlists import _login, _piece, _user

LIST = "/api/v1/recently-deleted"


def make_wav(frames: int = 800) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0\0" * frames)
    return buffer.getvalue()


def make_midi() -> bytes:
    """Format 0, one track: middle C on, then off a beat later."""
    events = bytes([0x00, 0x90, 60, 100, 0x60, 0x80, 60, 0, 0x00, 0xFF, 0x2F, 0x00])
    return (
        b"MThd"
        + (6).to_bytes(4, "big")
        + bytes([0, 0, 0, 1, 0, 96])
        + b"MTrk"
        + len(events).to_bytes(4, "big")
        + events
    )


MP3_FRAME = bytes([0xFF, 0xFB, 0x90, 0x64]) + bytes(400)
WAV = make_wav()
MIDI = make_midi()


async def _track(kit, piece, data=WAV, name="Accompaniment.wav", **form):
    return await kit.client.post(
        f"/api/v1/arrangements/{piece}/tracks",
        # The browser's type is ignored: the bytes decide.
        files={"file": (name, data, "application/octet-stream")},
        data={key: str(value) for key, value in form.items()},
    )


async def _member(kit, name="member"):
    await _user(kit, name)
    await _login(kit, name)


async def _detail(kit, piece):
    r = await kit.client.get(f"/api/v1/arrangements/{piece}")
    assert r.status_code == 200, r.text
    return r.json()


async def _listen_ids(kit):
    r = await kit.client.get("/api/v1/arrangements")
    assert r.status_code == 200, r.text
    return {item["id"]: item["listen_track_id"] for item in r.json()["items"]}


async def _listen_midi(kit):
    r = await kit.client.get("/api/v1/arrangements")
    return {item["id"]: item["listen_track_midi"] for item in r.json()["items"]}


# --- What a track may be --------------------------------------------------------


@pytest.mark.parametrize(
    ("head", "fmt"),
    [
        (b"MThd\0\0\0\x06", "midi"),
        (b"fLaC\0\0\0\x22", "flac"),
        (b"OggS\0\x02\0\0", "ogg"),
        (b"RIFF\x24\0\0\0WAVE", "wav"),
        (b"\0\0\0\x20ftypM4A ", "m4a"),
        (b"ID3\x04\0\0\0\0", "mp3"),
        (MP3_FRAME[:12], "mp3"),
    ],
)
def test_sniff_reads_the_format_from_the_bytes(head, fmt):
    assert sniff(head) == fmt


@pytest.mark.parametrize(
    "head",
    [
        b"%PDF-1.7\n%",
        b"\x89PNG\r\n\x1a\n",
        b"just some text",
        b"RIFF\x24\0\0\0AVI ",  # RIFF, but a video
        bytes([0xFF, 0xF1, 0x50, 0x80]),  # AAC in ADTS (layer 00), not MPEG audio
        bytes([0xFF, 0xFB, 0xF0, 0x64]),  # bitrate index 1111 is invalid
        bytes([0xFF, 0xFB, 0x9C, 0x64]),  # sample-rate index 11 is reserved
        b"",
    ],
)
def test_sniff_refuses_what_isnt_audio_or_midi(head):
    with pytest.raises(NotATrackError):
        sniff(head)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, None),
        ("bytes=0-", (0, 99)),
        ("bytes=0-0", (0, 0)),
        ("bytes=10-19", (10, 19)),
        ("bytes=90-500", (90, 99)),  # clamped to the end
        ("bytes=-5", (95, 99)),
        ("bytes=-500", (0, 99)),
        ("bytes=0-1,5-9", None),  # several ranges: the whole file
        ("items=0-5", None),
        ("bytes=9-3", None),  # backwards: ignored
        ("bytes=-", None),
    ],
)
def test_byte_range(header, expected):
    assert byte_range(header, 100) == expected


@pytest.mark.parametrize("header", ["bytes=100-", "bytes=500-600", "bytes=-0"])
def test_byte_range_past_the_end_is_unsatisfiable(header):
    with pytest.raises(RangeNotSatisfiable):
        byte_range(header, 100)


def test_the_upload_size_cap_covers_track_uploads():
    assert f"/api/v1/arrangements/{uuid.uuid4()}/tracks".startswith(LIMITED_UPLOADS)


# --- Upload, list, play ---------------------------------------------------------


async def test_upload_lists_the_track_on_its_piece(app_kit):
    await _member(app_kit)
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    r = await _track(app_kit, piece, duration_ms=100)
    assert r.status_code == 201, r.text
    whole = r.json()
    assert (
        whole["label"],
        whole["format"],
        whole["media_type"],
        whole["part_id"],
        whole["duration_ms"],
    ) == (
        "Accompaniment",
        "wav",
        "audio/wav",
        None,
        100,
    )
    assert whole["file_size_bytes"] == len(WAV)
    r = await _track(
        app_kit, piece, data=MIDI, name="cello.mid", label="  Cello line  ", part_id=cello
    )
    assert r.status_code == 201, r.text
    pinned = r.json()
    assert (pinned["label"], pinned["format"], pinned["media_type"], pinned["part_id"]) == (
        "Cello line",
        "midi",
        "audio/midi",
        cello,
    )
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [
        whole["id"],
        pinned["id"],
    ]


async def test_upload_refusals(app_kit, monkeypatch):
    await _member(app_kit)
    piece, (full,) = await _piece(app_kit, "Hymn")
    other, (elsewhere,) = await _piece(app_kit, "Other")

    r = await _track(app_kit, piece, data=b"%PDF-1.7\n% a score, not a track", name="score.mp3")
    assert (r.status_code, r.json()["detail"]) == (415, "not_a_track")
    r = await _track(app_kit, piece, data=b"", name="empty.wav")
    assert (r.status_code, r.json()["detail"]) == (415, "not_a_track")
    r = await _track(app_kit, piece, part_id=elsewhere)
    assert (r.status_code, r.json()["detail"]) == (422, "part_not_found")
    r = await _track(app_kit, uuid.uuid4())
    assert (r.status_code, r.json()["detail"]) == (404, "arrangement_not_found")
    r = await _track(app_kit, piece, duration_ms=-1)
    assert r.status_code == 422

    second, cello = await _piece(app_kit, "Duo", extra_part="Cello")
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{second}/parts/{cello[1]}")
    ).status_code == 204
    r = await _track(app_kit, second, part_id=cello[1])
    assert (r.status_code, r.json()["detail"]) == (422, "part_not_found")

    monkeypatch.setenv("OPENCLEF_MAX_UPLOAD_MB", "1")
    r = await _track(app_kit, piece, data=make_wav(frames=600_000))
    assert (r.status_code, r.json()["detail"]) == (413, "upload_too_large")

    async with app_kit.sessionmaker() as s:
        assert (await s.execute(select(Track))).first() is None


async def test_file_is_served_whole_or_by_range(app_kit):
    await _member(app_kit)
    piece, _ = await _piece(app_kit, "Hymn")
    track = (await _track(app_kit, piece, data=MP3_FRAME, name="take.bin")).json()
    url = f"/api/v1/tracks/{track['id']}/file"
    size = len(MP3_FRAME)

    r = await app_kit.client.get(url)
    assert r.status_code == 200 and r.content == MP3_FRAME
    assert r.headers["content-type"] == "audio/mpeg"  # sniffed; it was uploaded as octet-stream
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-length"] == str(size)
    assert r.headers["content-disposition"].startswith("inline")

    r = await app_kit.client.get(url, headers={"Range": "bytes=2-9"})
    assert r.status_code == 206 and r.content == MP3_FRAME[2:10]
    assert r.headers["content-range"] == f"bytes 2-9/{size}"
    assert r.headers["content-length"] == "8"

    r = await app_kit.client.get(url, headers={"Range": "bytes=-4"})
    assert r.status_code == 206 and r.content == MP3_FRAME[-4:]

    r = await app_kit.client.get(url, headers={"Range": f"bytes={size}-"})
    assert r.status_code == 416 and r.headers["content-range"] == f"bytes */{size}"

    r = await app_kit.client.get(url, params={"download": "true"})
    assert r.headers["content-disposition"].startswith("attachment")
    assert "take.mp3" in r.headers["content-disposition"]


async def test_missing_file_is_a_404(app_kit):
    await _member(app_kit)
    piece, _ = await _piece(app_kit, "Hymn")
    track = (await _track(app_kit, piece)).json()
    async with app_kit.sessionmaker() as s:
        key = (await s.execute(select(Track.storage_key))).scalar_one()
    await app_kit.storage.delete(key)
    for headers in ({}, {"Range": "bytes=0-3"}):
        r = await app_kit.client.get(f"/api/v1/tracks/{track['id']}/file", headers=headers)
        assert (r.status_code, r.json()["detail"]) == (404, "file_missing")


async def test_patch_renames_and_repins(app_kit):
    await _member(app_kit)
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    other, (elsewhere,) = await _piece(app_kit, "Other")
    track = (await _track(app_kit, piece)).json()
    url = f"/api/v1/tracks/{track['id']}"

    r = await app_kit.client.patch(url, json={"label": " Slow ", "part_id": cello})
    assert r.status_code == 200 and (r.json()["label"], r.json()["part_id"]) == ("Slow", cello)
    r = await app_kit.client.patch(url, json={"label": "Slower"})
    assert (r.json()["label"], r.json()["part_id"]) == ("Slower", cello)  # unsent field kept
    r = await app_kit.client.patch(url, json={"part_id": None})
    assert r.json()["part_id"] is None
    r = await app_kit.client.patch(url, json={"part_id": elsewhere})
    assert (r.status_code, r.json()["detail"]) == (422, "part_not_found")
    r = await app_kit.client.patch(url, json={"label": "   "})
    assert (r.status_code, r.json()["detail"]) == (422, "label_required")
    r = await app_kit.client.patch(url, json={"format": "mp3"})
    assert r.status_code == 422


async def test_library_cards_offer_a_recording_before_midi(app_kit):
    await _member(app_kit)
    plain, _ = await _piece(app_kit, "Plain")
    midi_only, _ = await _piece(app_kit, "Midi only")
    mixed, (full, cello) = await _piece(app_kit, "Mixed", extra_part="Cello")
    only_midi = (await _track(app_kit, midi_only, data=MIDI, name="a.mid")).json()
    first_midi = (await _track(app_kit, mixed, data=MIDI, name="first.mid")).json()
    on_cello = (await _track(app_kit, mixed, part_id=cello)).json()
    later = (await _track(app_kit, mixed, data=MP3_FRAME)).json()

    listen = await _listen_ids(app_kit)
    # A recording wins over an earlier MIDI track; MIDI alone is still offered.
    assert (listen[plain], listen[midi_only], listen[mixed]) == (
        None,
        only_midi["id"],
        on_cello["id"],
    )
    midi = await _listen_midi(app_kit)
    assert (midi[plain], midi[midi_only], midi[mixed]) == (False, True, False)

    # The cello part goes: its track does too, so the card offers the next.
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{mixed}/parts/{cello}")
    ).status_code == 204
    assert (await _listen_ids(app_kit))[mixed] == later["id"]
    assert (await app_kit.client.delete(f"/api/v1/tracks/{later['id']}")).status_code == 204
    assert (await _listen_ids(app_kit))[mixed] == first_midi["id"]
    assert (await app_kit.client.delete(f"/api/v1/tracks/{first_midi['id']}")).status_code == 204
    assert (await _listen_ids(app_kit))[mixed] is None


# --- Deleted parts, pieces and tracks -------------------------------------------

# A valid request for each route that takes a track id, so the only reason
# to refuse is the target. A route added later fails the check below until
# it's listed here.
TRACK_ROUTES = {
    ("GET", "/api/v1/tracks/{track_id}/file"): None,
    ("PATCH", "/api/v1/tracks/{track_id}"): {"label": "Renamed"},
    ("DELETE", "/api/v1/tracks/{track_id}"): None,
}


def test_every_track_route_is_checked_below():
    found = {
        (method, path)
        for method, path in api_routes()
        if "{track_id}" in path and not path.startswith(LIST)
    }
    assert found == set(TRACK_ROUTES)


async def _refused_everywhere(kit, track_id):
    for (method, path), body in TRACK_ROUTES.items():
        r = await kit.client.request(method, path.format(track_id=track_id), json=body)
        assert (r.status_code, r.json().get("detail")) == (404, "track_not_found"), (
            method,
            path,
            r.text,
        )


async def test_no_route_reaches_a_deleted_track(app_kit):
    await _member(app_kit)
    piece, _ = await _piece(app_kit, "Hymn")
    gone = (await _track(app_kit, piece)).json()["id"]
    kept = (await _track(app_kit, piece)).json()["id"]
    assert (await app_kit.client.delete(f"/api/v1/tracks/{gone}")).status_code == 204
    await _refused_everywhere(app_kit, gone)
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [kept]
    # The same requests work on the one still there (DELETE last).
    for (method, path), body in TRACK_ROUTES.items():
        r = await app_kit.client.request(method, path.format(track_id=kept), json=body)
        assert r.status_code < 300, (method, path, r.text)


async def test_a_pinned_track_goes_and_comes_back_with_its_part(app_kit):
    await _member(app_kit)
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    pinned = (await _track(app_kit, piece, part_id=cello)).json()["id"]
    whole = (await _track(app_kit, piece)).json()["id"]

    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    ).status_code == 204
    await _refused_everywhere(app_kit, pinned)
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [whole]
    # Not listed on its own: it comes back with the part.
    assert (await app_kit.client.get(LIST)).json()["tracks"] == []
    r = await app_kit.client.post(
        f"/api/v1/arrangements/{piece}/tracks",
        files={"file": ("x.wav", WAV)},
        data={"part_id": cello},
    )
    assert r.status_code == 422  # nor can a new one be pinned to it

    assert (await app_kit.client.post(f"{LIST}/parts/{cello}/restore")).status_code == 200
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [pinned, whole]
    assert (await app_kit.client.get(f"/api/v1/tracks/{pinned}/file")).status_code == 200


async def test_tracks_go_and_come_back_with_their_piece(app_kit):
    await _user(app_kit, "admin", role=UserRole.ADMIN)
    await _login(app_kit, "admin")
    piece, _ = await _piece(app_kit, "Hymn")
    track = (await _track(app_kit, piece)).json()["id"]
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{piece}")).status_code == 204
    await _refused_everywhere(app_kit, track)
    assert (await app_kit.client.post(f"{LIST}/pieces/{piece}/restore")).status_code == 200
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [track]


async def test_recently_deleted_lists_and_restores_tracks(app_kit):
    await _member(app_kit, "uploader")
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    pinned = (await _track(app_kit, piece, part_id=cello, label="Cello line")).json()["id"]
    whole = (await _track(app_kit, piece, label="Full")).json()["id"]
    for track in (whole, pinned):
        assert (await app_kit.client.delete(f"/api/v1/tracks/{track}")).status_code == 204

    # Anyone may restore, as with parts.
    await app_kit.client.post("/api/v1/auth/logout")
    await _member(app_kit, "someone")
    listed = (await app_kit.client.get(LIST)).json()["tracks"]
    assert [
        (t["id"], t["label"], t["part_label"], t["arrangement_title"], t["deleted_by_username"])
        for t in listed
    ] == [
        (pinned, "Cello line", "Cello", "Trio", "uploader"),
        (whole, "Full", None, "Trio", "uploader"),
    ]
    assert listed[0]["format"] == "wav" and listed[0]["purge_after"] > listed[0]["deleted_at"]

    # Its part went too: it can't come back without it.
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    ).status_code == 204
    assert [t["id"] for t in (await app_kit.client.get(LIST)).json()["tracks"]] == [whole]
    r = await app_kit.client.post(f"{LIST}/tracks/{pinned}/restore")
    assert (r.status_code, r.json()["detail"]) == (409, "part_deleted")

    r = await app_kit.client.post(f"{LIST}/tracks/{whole}/restore")
    assert r.status_code == 200 and r.json()["arrangement_id"] == piece
    r = await app_kit.client.post(f"{LIST}/tracks/{whole}/restore")
    assert (r.status_code, r.json()["detail"]) == (404, "deleted_track_not_found")
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [whole]

    # The part comes back on its own; the track deleted on its own doesn't.
    assert (await app_kit.client.post(f"{LIST}/parts/{cello}/restore")).status_code == 200
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [whole]
    assert (await app_kit.client.post(f"{LIST}/tracks/{pinned}/restore")).status_code == 200
    assert [t["id"] for t in (await _detail(app_kit, piece))["tracks"]] == [pinned, whole]


async def test_restoring_a_track_on_a_deleted_piece_is_refused(app_kit):
    await _user(app_kit, "admin", role=UserRole.ADMIN)
    await _login(app_kit, "admin")
    piece, _ = await _piece(app_kit, "Hymn")
    track = (await _track(app_kit, piece)).json()["id"]
    assert (await app_kit.client.delete(f"/api/v1/tracks/{track}")).status_code == 204
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{piece}")).status_code == 204
    assert (await app_kit.client.get(LIST)).json()["tracks"] == []
    r = await app_kit.client.post(f"{LIST}/tracks/{track}/restore")
    assert (r.status_code, r.json()["detail"]) == (409, "piece_deleted")


# --- Erased with their files ----------------------------------------------------


async def _keys(kit) -> dict[uuid.UUID, str]:
    async with kit.sessionmaker() as s:
        return dict((await s.execute(select(Track.id, Track.storage_key))).all())


async def test_every_purge_erases_track_files(app_kit):
    await _user(app_kit, "admin", role=UserRole.ADMIN)
    await _login(app_kit, "admin")
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    doomed, _ = await _piece(app_kit, "Doomed")
    kept = (await _track(app_kit, piece)).json()["id"]
    own = (await _track(app_kit, piece)).json()["id"]
    pinned = (await _track(app_kit, piece, part_id=cello)).json()["id"]
    on_piece = (await _track(app_kit, doomed)).json()["id"]
    keys = {str(k): v for k, v in (await _keys(app_kit)).items()}
    for key in keys.values():
        assert await app_kit.storage.exists(key)

    assert (await app_kit.client.delete(f"/api/v1/tracks/{own}")).status_code == 204
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    ).status_code == 204
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{doomed}")).status_code == 204

    # Not yet: nothing is due.
    early = await purge_after_retention(app_kit, days=1)
    assert (early.tracks, early.parts, early.pieces) == (0, 0, 0)
    for key in keys.values():
        assert await app_kit.storage.exists(key)

    purged = await purge_after_retention(app_kit)
    assert (purged.tracks, purged.parts, purged.pieces, purged.failed) == (1, 1, 1, 0)
    assert set(map(str, (await _keys(app_kit)))) == {kept}
    assert await app_kit.storage.exists(keys[kept])
    for track in (own, pinned, on_piece):
        assert not await app_kit.storage.exists(keys[track]), track


async def test_backup_manifest_lists_track_files(app_kit):
    await _member(app_kit)
    piece, _ = await _piece(app_kit, "Hymn")
    live = (await _track(app_kit, piece)).json()["id"]
    deleted = (await _track(app_kit, piece, data=MIDI, name="a.mid")).json()["id"]
    assert (await app_kit.client.delete(f"/api/v1/tracks/{deleted}")).status_code == 204
    keys = {str(k): v for k, v in (await _keys(app_kit)).items()}
    async with app_kit.sessionmaker() as s:
        listed = await manifest(s, created_at=datetime.now(UTC), version="test")
    tracks = {f["track_id"]: f for f in listed["files"] if f["kind"] == "track"}
    assert set(tracks) == {live, deleted}  # waiting in Recently deleted counts
    assert tracks[live]["key"] == keys[live] and tracks[live]["size"] == len(WAV)
    assert len(tracks[live]["sha256"]) == 64
