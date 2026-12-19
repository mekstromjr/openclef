"""Tags on pieces (openclef#77): set on upload and edit, suggestions,
filtering by several tags."""

from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.library import ArrangementTag, Tag
from openclef.models.user import User
from openclef.services.tags import normalize_tags
from tests.pdf_fixtures import make_pdf

PASSWORD = "hunter2hunter2"


async def _user(kit, username, role=UserRole.USER) -> User:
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


async def _upload(kit, title, **meta) -> str:
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(), "application/pdf")},
        data={"metadata": json.dumps({"title": title, **meta})},
    )
    assert r.status_code == 201, r.text
    return r.json()["arrangement"]["id"]


async def _tags(kit, arrangement_id) -> list[str]:
    r = await kit.client.get(f"/api/v1/arrangements/{arrangement_id}")
    assert r.status_code == 200
    return r.json()["tags"]


async def _patch(kit, arrangement_id, **body):
    return await kit.client.patch(f"/api/v1/arrangements/{arrangement_id}", json=body)


async def _titles(kit, **params) -> list[str]:
    r = await kit.client.get("/api/v1/arrangements", params={"sort": "title", **params})
    assert r.status_code == 200, r.text
    return [item["title"] for item in r.json()["items"]]


def test_normalize_trims_collapses_and_drops_repeats():
    assert normalize_tags(["  Hymns ", "hymns", "Movie   Soundtrack", "", "  ", "Choral"]) == [
        "Hymns",
        "Movie Soundtrack",
        "Choral",
    ]


async def test_upload_and_edit_set_the_whole_list(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    piece = await _upload(app_kit, "Abide with Me", tags=["Hymns", "Choral"])
    assert await _tags(app_kit, piece) == ["Choral", "Hymns"]

    r = await _patch(app_kit, piece, tags=["Hymns", "A cappella"])
    assert r.status_code == 200, r.text
    assert r.json()["tags"] == ["A cappella", "Hymns"]

    # Leaving tags out of an edit keeps them; [] removes them all.
    assert (await _patch(app_kit, piece, title="Abide With Me")).status_code == 200
    assert await _tags(app_kit, piece) == ["A cappella", "Hymns"]
    assert (await _patch(app_kit, piece, tags=[])).json()["tags"] == []


async def test_same_tag_any_spelling_is_one_tag(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    first = await _upload(app_kit, "One", tags=["Hymns"])
    second = await _upload(app_kit, "Two", tags=["hymns", " HYMNS "])
    assert await _tags(app_kit, second) == ["Hymns"]
    async with app_kit.sessionmaker() as s:
        assert (await s.execute(select(Tag.name))).scalars().all() == ["Hymns"]
    assert await _titles(app_kit, tag="HYMNS") == ["One", "Two"]
    assert first != second


async def test_a_tag_that_stays_keeps_who_added_it(app_kit):
    # Any member edits tags (openclef#85): each link remembers who added it.
    owner = await _user(app_kit, "owner")
    other = await _user(app_kit, "other")
    await _login(app_kit, "owner")
    piece = await _upload(app_kit, "Shared")
    await _login(app_kit, "other")
    assert (await _patch(app_kit, piece, tags=["Hymns"])).status_code == 200
    await _login(app_kit, "owner")
    assert (await _patch(app_kit, piece, tags=["Hymns", "Choral"])).status_code == 200

    async with app_kit.sessionmaker() as s:
        rows = dict(
            (
                await s.execute(
                    select(Tag.name, ArrangementTag.added_by)
                    .join(ArrangementTag, ArrangementTag.tag_id == Tag.id)
                    .where(ArrangementTag.arrangement_id == uuid.UUID(piece))
                )
            ).all()
        )
    assert rows == {"Hymns": other.id, "Choral": owner.id}


async def test_bad_tags_are_refused(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    piece = await _upload(app_kit, "Piece")
    for bad in (["   "], ["x" * 65], "Hymns", [1]):
        r = await _patch(app_kit, piece, tags=bad)
        assert r.status_code == 422, (bad, r.text)


async def test_filter_by_several_tags_means_all_of_them(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    await _upload(app_kit, "Abide with Me", tags=["Hymns", "Choral"])
    await _upload(app_kit, "Amazing Grace", tags=["Hymns"])
    await _upload(app_kit, "Lux Aurumque", tags=["Choral", "A cappella"])

    assert await _titles(app_kit, tag="Hymns") == ["Abide with Me", "Amazing Grace"]
    assert await _titles(app_kit, tag=["Hymns", "Choral"]) == ["Abide with Me"]

    # The tag facet counts within the tags already chosen, so every tag it
    # offers next really narrows to that many pieces.
    r = await app_kit.client.get("/api/v1/arrangements", params={"tag": "Choral"})
    counts = {f["value"]: f["count"] for f in r.json()["facets"]["tag"]}
    assert counts == {"Choral": 2, "Hymns": 1, "A cappella": 1}


async def test_suggestions_count_every_piece_in_the_library(app_kit):
    await _user(app_kit, "other")
    await _login(app_kit, "other")
    await _upload(app_kit, "Theirs", tags=["Choir Project", "Hymns"])

    await _user(app_kit, "member")
    await _login(app_kit, "member")
    await _upload(app_kit, "Amazing Grace", tags=["Hymns", "Movie Soundtrack"])

    r = await app_kit.client.get("/api/v1/arrangements/tags")
    assert r.status_code == 200, r.text
    # The library is shared (openclef#85): pieces others added count too.
    assert r.json() == [
        {"value": "Hymns", "count": 2},
        {"value": "Choir Project", "count": 1},
        {"value": "Movie Soundtrack", "count": 1},
    ]

    r = await app_kit.client.get("/api/v1/arrangements/tags", params={"q": "SOUND"})
    assert r.json() == [{"value": "Movie Soundtrack", "count": 1}]
    r = await app_kit.client.get("/api/v1/arrangements/tags", params={"q": "choir"})
    assert r.json() == [{"value": "Choir Project", "count": 1}]
    # LIKE wildcards in the text are matched literally.
    r = await app_kit.client.get("/api/v1/arrangements/tags", params={"q": "%"})
    assert r.json() == []


async def test_suggestions_need_login(app_kit):
    r = await app_kit.client.get("/api/v1/arrangements/tags")
    assert r.status_code == 401
