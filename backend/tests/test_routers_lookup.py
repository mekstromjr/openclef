"""Looking pieces up and filling them from MusicBrainz (openclef#42)."""

from __future__ import annotations

import json
import uuid

import httpx

from openclef.auth.hashing import hash_password
from openclef.config import Settings
from openclef.models.library import Arrangement
from openclef.models.user import User
from openclef.routers._deps import get_musicbrainz
from openclef.services.musicbrainz import MusicBrainz
from tests.pdf_fixtures import make_pdf
from tests.test_musicbrainz import MOONLIGHT, FakeMusicBrainz

PASSWORD = "hunter2hunter2"


async def _signed_in(kit, fake=None):
    async with kit.sessionmaker() as s:
        s.add(User(username="member", password_hash=hash_password(PASSWORD)))
        await s.commit()
    r = await kit.client.post(
        "/api/v1/auth/login", json={"username": "member", "password": PASSWORD}
    )
    assert r.status_code == 200
    fake = fake or FakeMusicBrainz()

    from openclef import main as app_main

    async def no_wait(_seconds):
        return None

    app_main.app.dependency_overrides[get_musicbrainz] = lambda: MusicBrainz(
        app_main.app.state.redis,
        Settings(),
        transport=httpx.MockTransport(fake),
        sleep=no_wait,
        slot_ms=1,
    )
    return fake


async def _upload(kit, origins=None, **meta):
    data = {"metadata": json.dumps(meta)}
    if origins is not None:
        data["origins"] = origins
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=1), "application/pdf")},
        data=data,
    )
    assert r.status_code == 201, r.text
    return r.json()["arrangement"]


# --- Finding works ------------------------------------------------------


async def test_find_works_lists_candidates_and_the_one_match(app_kit):
    await _signed_in(app_kit)
    r = await app_kit.client.get(
        "/api/v1/lookup/works", params={"title": "Moonlight Sonata", "composer": "Beethoven"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["best"] == MOONLIGHT
    first = body["candidates"][0]
    assert first["id"] == MOONLIGHT and first["passes"] is True
    assert first["composer"] == ["Beethoven, Ludwig van"]
    assert first["catalogue"][0] == "op. 27 no. 2"


async def test_find_works_needs_a_signed_in_member(app_kit):
    r = await app_kit.client.get("/api/v1/lookup/works", params={"title": "Sonata"})
    assert r.status_code == 401


async def test_musicbrainz_down_is_a_503_not_an_error(app_kit):
    await _signed_in(app_kit, FakeMusicBrainz(busy=10))
    r = await app_kit.client.get("/api/v1/lookup/works", params={"title": "Moonlight Sonata"})
    assert r.status_code == 503
    assert r.json()["detail"] == "lookup_unavailable"


async def test_a_work_gives_the_fields_it_can_fill(app_kit):
    await _signed_in(app_kit)
    r = await app_kit.client.get(f"/api/v1/lookup/works/{MOONLIGHT}")
    assert r.status_code == 200
    body = r.json()
    assert body["url"] == f"https://musicbrainz.org/work/{MOONLIGHT}"
    assert body["fields"]["key_signature"] == "C# minor"


async def test_an_unknown_work_is_404(app_kit):
    await _signed_in(app_kit)
    r = await app_kit.client.get(f"/api/v1/lookup/works/{uuid.uuid4()}")
    assert r.status_code == 404


# --- Filling a piece ----------------------------------------------------


async def _fill(kit, arrangement_id, fields):
    return await kit.client.post(
        f"/api/v1/arrangements/{arrangement_id}/musicbrainz",
        json={"work_id": MOONLIGHT, "fields": fields},
    )


async def test_filling_sets_empty_fields_and_marks_them(app_kit):
    await _signed_in(app_kit)
    piece = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    r = await _fill(
        app_kit, piece["id"], ["key_signature", "opus_catalog_number", "composition_year"]
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key_signature"] == "C# minor"
    assert body["opus_catalog_number"] == "op. 27 no. 2"
    assert body["composition_year"] == 1801
    assert body["musicbrainz_work_id"] == MOONLIGHT
    assert {link["type"] for link in body["external_links_jsonb"]} == {
        "musicbrainz",
        "imslp",
        "wikidata",
    }
    assert body["field_origins"]["key_signature"] == "musicbrainz"


async def test_filling_never_overwrites_a_typed_value(app_kit):
    """Re-enrichment keeps what people typed (the issue's acceptance)."""
    await _signed_in(app_kit)
    piece = await _upload(
        app_kit, title="Moonlight Sonata", composer=["Beethoven"], key_signature="D major"
    )
    r = await _fill(
        app_kit, piece["id"], ["title", "composer", "key_signature", "opus_catalog_number"]
    )
    body = r.json()
    assert body["title"] == "Moonlight Sonata"
    assert body["composer"] == ["Beethoven"]
    assert body["key_signature"] == "D major"
    assert body["opus_catalog_number"] == "op. 27 no. 2"
    assert body["field_origins"]["title"] == "user"


async def test_filling_replaces_values_nobody_typed(app_kit):
    await _signed_in(app_kit)
    # No title given: it comes from the file name.
    piece = await _upload(app_kit)
    assert piece["field_origins"]["title"] in {"pdf", "filename"}
    r = await _fill(app_kit, piece["id"], ["title"])
    assert r.json()["title"].startswith("Sonata for Piano no. 14")


async def test_only_the_named_fields_change(app_kit):
    await _signed_in(app_kit)
    piece = await _upload(app_kit, title="Moonlight Sonata")
    body = (
        await _fill(app_kit, piece["id"], ["key_signature", "not_a_field", "difficulty"])
    ).json()
    assert body["key_signature"] == "C# minor"
    assert body["composer"] == []
    assert body["composition_year"] is None


async def test_filling_keeps_links_already_there(app_kit):
    await _signed_in(app_kit)
    mine = {"type": "imslp", "url": "https://imslp.org/wiki/Mine"}
    piece = await _upload(app_kit, title="Moonlight Sonata", external_links_jsonb=[mine])
    body = (await _fill(app_kit, piece["id"], [])).json()
    assert body["external_links_jsonb"][0] == mine
    assert len(body["external_links_jsonb"]) == 4
    again = (await _fill(app_kit, piece["id"], [])).json()
    assert len(again["external_links_jsonb"]) == 4


async def test_filling_a_deleted_piece_is_404(app_kit):
    await _signed_in(app_kit)
    piece = await _upload(app_kit, title="Moonlight Sonata")
    async with app_kit.sessionmaker() as s:
        row = await s.get(Arrangement, uuid.UUID(piece["id"]))
        from sqlalchemy import func

        row.deleted_at = func.now()
        await s.commit()
    assert (await _fill(app_kit, piece["id"], ["key_signature"])).status_code == 404


async def test_filling_with_musicbrainz_down_changes_nothing(app_kit):
    await _signed_in(app_kit, FakeMusicBrainz(busy=10))
    piece = await _upload(app_kit, title="Moonlight Sonata")
    r = await _fill(app_kit, piece["id"], ["key_signature"])
    assert r.status_code == 503
    detail = (await app_kit.client.get(f"/api/v1/arrangements/{piece['id']}")).json()
    assert detail["key_signature"] is None and detail["musicbrainz_work_id"] is None


# --- Where values came from ---------------------------------------------


async def test_saving_the_edit_form_unchanged_marks_nothing_typed(app_kit):
    """The edit form sends every field; only real changes become "user",
    so a later lookup can still fill the rest."""
    await _signed_in(app_kit)
    piece = await _upload(app_kit, title="Moonlight Sonata")
    await _fill(app_kit, piece["id"], ["key_signature"])
    r = await app_kit.client.patch(
        f"/api/v1/arrangements/{piece['id']}",
        json={
            "title": "Moonlight Sonata",
            "key_signature": "C# minor",
            "composer": [],
            "notes": "Slow",
        },
    )
    origins = r.json()["field_origins"]
    assert origins["key_signature"] == "musicbrainz"
    assert origins["notes"] == "user"
    assert "composer" not in origins


async def test_upload_marks_values_the_dialog_took_from_a_lookup(app_kit):
    await _signed_in(app_kit)
    piece = await _upload(
        app_kit,
        origins=json.dumps(["key_signature", "composer", "difficulty", "nonsense"]),
        title="Moonlight Sonata",
        key_signature="C# minor",
        musicbrainz_work_id=MOONLIGHT,
        external_links_jsonb=[
            {"type": "musicbrainz", "url": f"https://musicbrainz.org/work/{MOONLIGHT}"}
        ],
    )
    assert piece["musicbrainz_work_id"] == MOONLIGHT
    origins = piece["field_origins"]
    assert "musicbrainz_work_id" not in origins and "external_links_jsonb" not in origins
    assert origins["key_signature"] == "musicbrainz"
    assert origins["title"] == "user"
    # Not sent, so not marked; not a lookup field, so ignored.
    assert "composer" not in origins and "difficulty" not in origins


async def test_a_malformed_origins_hint_is_ignored(app_kit):
    await _signed_in(app_kit)
    piece = await _upload(app_kit, origins="{not json", title="Moonlight Sonata")
    assert piece["field_origins"] == {"title": "user"}
