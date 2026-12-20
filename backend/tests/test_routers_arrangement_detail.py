"""GET/PATCH/DELETE /api/v1/arrangements/{id}."""

from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.library import Arrangement, Part
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.user import User
from tests.factories import purge_after_retention
from tests.pdf_fixtures import make_pdf
from tests.storage_keys import with_keys

PASSWORD = "hunter2hunter2"


async def _user(kit, username, role=UserRole.USER):
    async with kit.sessionmaker() as s:
        user = User(username=username, password_hash=hash_password(PASSWORD), role=role)
        s.add(user)
        await s.commit()
        return user


async def _login(kit, username):
    r = await kit.client.post(
        "/api/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert r.status_code == 200


async def _upload(kit, title="Trio", **meta):
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=2), "application/pdf")},
        data={"metadata": json.dumps({"title": title, **meta})},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_detail_includes_parts_in_upload_order(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    body = await _upload(app_kit, instrumentation=["Piano", "Cello"])
    arrangement_id = body["arrangement"]["id"]
    r = await app_kit.client.post(
        f"/api/v1/arrangements/{arrangement_id}/parts",
        files={"file": ("cello.pdf", make_pdf(), "application/pdf")},
        data={"instrument": "Cello"},
    )
    assert r.status_code == 201

    detail = (await app_kit.client.get(f"/api/v1/arrangements/{arrangement_id}")).json()
    assert detail["title"] == "Trio"
    assert [part["label"] for part in detail["parts"]] == ["Full Score", "Cello"]
    assert detail["tags"] == []


async def test_detail_unknown_is_404(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    r = await app_kit.client.get(f"/api/v1/arrangements/{uuid.uuid4()}")
    assert r.status_code == 404


async def test_any_member_edits_and_edits_are_marked_user(app_kit):
    await _user(app_kit, "uploader")
    await _login(app_kit, "uploader")
    arrangement_id = (await _upload(app_kit))["arrangement"]["id"]
    await _user(app_kit, "relative")

    # The library is shared: someone who didn't add it edits it too.
    await _login(app_kit, "relative")
    r = await app_kit.client.patch(
        f"/api/v1/arrangements/{arrangement_id}",
        json={"title": "Piano Trio No. 1", "key_signature": "Gb major", "difficulty": 4},
    )
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["title"] == "Piano Trio No. 1"
    assert detail["key_signature"] == "Gb major"
    assert detail["difficulty"] == 4
    assert detail["added_by_username"] == "uploader"  # editing doesn't change who added it

    async with app_kit.sessionmaker() as s:
        from openclef.models.library import Arrangement

        row = await s.get(Arrangement, uuid.UUID(arrangement_id))
        assert row.field_origins_jsonb["key_signature"] == "user"


async def test_patch_rejects_bad_values(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    arrangement_id = (await _upload(app_kit))["arrangement"]["id"]
    for bad in ({"title": ""}, {"difficulty": 7}, {"key_signature": "H major"}, {"nope": 1}):
        r = await app_kit.client.patch(f"/api/v1/arrangements/{arrangement_id}", json=bad)
        assert r.status_code == 422, (bad, r.text)


async def test_patch_can_clear_an_optional_field(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    arrangement_id = (await _upload(app_kit, difficulty=3))["arrangement"]["id"]
    r = await app_kit.client.patch(
        f"/api/v1/arrangements/{arrangement_id}", json={"difficulty": None}
    )
    assert r.status_code == 200
    assert r.json()["difficulty"] is None


async def test_patch_refuses_null_for_a_list_and_clears_it_with_empty(app_kit):
    # openclef#100: null for a NOT NULL list reached the database (a 500).
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    arrangement_id = (await _upload(app_kit, composer=["Fauré"]))["arrangement"]["id"]
    url = f"/api/v1/arrangements/{arrangement_id}"
    for field in (
        "composer",
        "arranger",
        "lyricist",
        "instrumentation",
        "alternative_titles",
        "language",
    ):
        r = await app_kit.client.patch(url, json={field: None})
        assert (r.status_code, r.json()["detail"]) == (422, f"{field}_cannot_be_null"), r.text
    r = await app_kit.client.patch(url, json={"composer": []})
    assert r.status_code == 200 and r.json()["composer"] == []


async def test_patch_sets_and_clears_the_musicbrainz_work(app_kit):
    # openclef#100: strict mode refused the id as a JSON string.
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    arrangement_id = (await _upload(app_kit))["arrangement"]["id"]
    url = f"/api/v1/arrangements/{arrangement_id}"
    work = "5f2b9d3e-1c1a-4f3e-9b6a-0c8e2b7d4a11"
    r = await app_kit.client.patch(url, json={"musicbrainz_work_id": work})
    assert r.status_code == 200, r.text
    assert r.json()["musicbrainz_work_id"] == work
    r = await app_kit.client.patch(url, json={"musicbrainz_work_id": None})
    assert r.status_code == 200 and r.json()["musicbrainz_work_id"] is None
    assert (
        await app_kit.client.patch(url, json={"musicbrainz_work_id": "not-a-uuid"})
    ).status_code == 422


async def test_delete_by_an_admin_hides_the_piece_until_the_purge(app_kit):
    """A deleted piece is gone for everyone at once, but its rows and files
    wait for the purge after the retention (openclef#45)."""
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    body = await _upload(app_kit)
    await _user(app_kit, "boss", UserRole.ADMIN)
    await _login(app_kit, "boss")
    arrangement_id, part = body["arrangement"]["id"], await with_keys(app_kit, body["part"])
    r = await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}")
    assert r.status_code == 204
    assert (await app_kit.client.get(f"/api/v1/arrangements/{arrangement_id}")).status_code == 404
    assert (await app_kit.client.get(f"/api/v1/parts/{part['id']}/file")).status_code == 404
    assert (await app_kit.client.get("/api/v1/arrangements")).json()["total"] == 0
    await _login(app_kit, "member")
    assert (await app_kit.client.get(f"/api/v1/parts/{part['id']}/file")).status_code == 404
    assert await app_kit.storage.exists(part["storage_key"])

    assert (await purge_after_retention(app_kit, days=29)).pieces == 0
    assert await app_kit.storage.exists(part["storage_key"])
    assert (await purge_after_retention(app_kit)).pieces == 1
    assert not await app_kit.storage.exists(part["storage_key"])
    async with app_kit.sessionmaker() as s:
        assert await s.get(Part, uuid.UUID(part["id"])) is None
        assert await s.get(Arrangement, uuid.UUID(arrangement_id)) is None


async def test_only_an_admin_deletes_a_piece(app_kit):
    """Deleting a piece removes it for everyone: admins only, even for whoever
    added it (openclef#85)."""
    await _user(app_kit, "uploader")
    await _login(app_kit, "uploader")
    arrangement_id = (await _upload(app_kit))["arrangement"]["id"]
    await _user(app_kit, "relative")
    for member in ("relative", "uploader"):
        await _login(app_kit, member)
        r = await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}")
        assert (r.status_code, r.json()["detail"]) == (403, "admin_required"), member
    await _user(app_kit, "boss", UserRole.ADMIN)
    await _login(app_kit, "boss")
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}")
    ).status_code == 204
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}")
    ).status_code == 404


async def test_delete_piece_on_a_setlist_marks_its_entry(app_kit):
    user = await _user(app_kit, "member")
    await _login(app_kit, "member")
    arrangement_id = (await _upload(app_kit))["arrangement"]["id"]
    admin = await _user(app_kit, "boss", UserRole.ADMIN)
    await _login(app_kit, "boss")
    async with app_kit.sessionmaker() as s:
        setlist = Setlist(name="Recital", owner_id=user.id)
        s.add(setlist)
        await s.flush()
        s.add(
            SetlistItem(setlist_id=setlist.id, arrangement_id=uuid.UUID(arrangement_id), position=1)
        )
        await s.commit()
    r = await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}")
    assert r.status_code == 204
    async with app_kit.sessionmaker() as s:
        item = (await s.execute(select(SetlistItem))).scalar_one()
        assert (item.arrangement_id, item.title_snapshot, item.deleted_by) == (
            None,
            "Trio",
            admin.id,
        )
