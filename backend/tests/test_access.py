"""The access rule (openclef#85, TRD section 3.5) across every endpoint.

The library is shared: every member sees, opens, plays and edits every
piece, and only an admin deletes one. Setlists stay personal: one owner,
one piece on one setlist, and a viewer in each relationship to the owner.
Each case checks every read and write path, including PDF and thumbnail
bytes, so a single endpoint that forgets the filter fails here.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

import pytest
from sqlalchemy import select

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.notification import Notification
from openclef.models.setlist import SetlistItem
from openclef.models.user import User
from tests.pdf_fixtures import make_pdf
from tests.sharing import make_group, share_setlist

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
    assert r.status_code == 200, r.text


async def _upload(kit, title, composer="Composer"):
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=2), "application/pdf")},
        data={"metadata": json.dumps({"title": title, "composer": [composer]})},
    )
    assert r.status_code == 201, r.text
    return r.json()["arrangement"]["id"], r.json()["part"]["id"]


async def _setlist(kit, name, *pieces):
    r = await kit.client.post("/api/v1/setlists", json={"name": name})
    assert r.status_code == 201, r.text
    setlist_id = r.json()["id"]
    for piece in pieces:
        r = await kit.client.post(
            f"/api/v1/setlists/{setlist_id}/items", json={"arrangement_id": piece}
        )
        assert r.status_code == 201, r.text
    return setlist_id


async def _ids(kit, **params) -> set[str]:
    r = await kit.client.get("/api/v1/arrangements", params=params)
    assert r.status_code == 200, r.text
    return {item["id"] for item in r.json()["items"]}


@dataclass
class World:
    owner: User
    piece: str
    part: str
    setlist: str


async def _world(kit) -> World:
    owner = await _user(kit, "owner")
    await _login(kit, "owner")
    piece, part = await _upload(kit, "Owner's Trio", composer="Owner Composer")
    setlist = await _setlist(kit, "Owner's recital", piece)
    return World(owner=owner, piece=piece, part=part, setlist=setlist)


async def _as_owner(kit, world): ...


async def _setlist_viewer(kit, world, viewer):
    await share_setlist(kit, world.setlist, user_id=viewer.id)


async def _setlist_group_member(kit, world, viewer):
    group = await make_group(kit, world.owner.id, viewer.id)
    await share_setlist(kit, world.setlist, group_id=group)


async def _other_group_member(kit, world, viewer):
    # Same group as the owner, but the setlist isn't shared with it.
    await make_group(kit, world.owner.id, viewer.id)


async def _stranger(kit, world, viewer): ...


# (name, how the viewer relates to the setlist's owner, sees the setlist, role)
CASES = [
    ("owner", _as_owner, True, UserRole.USER),
    ("setlist_shared_with_user", _setlist_viewer, True, UserRole.USER),
    ("setlist_shared_with_group", _setlist_group_member, True, UserRole.USER),
    ("member_of_group_with_nothing_shared", _other_group_member, False, UserRole.USER),
    ("stranger", _stranger, False, UserRole.USER),
    # Admin is for managing accounts: it grants nothing on someone's setlist.
    ("admin_not_shared", _stranger, False, UserRole.ADMIN),
]
IDS = [case[0] for case in CASES]


async def _viewer(kit, world, name, relate, role):
    if relate is _as_owner:
        return world.owner
    viewer = await _user(kit, f"viewer_{name}", role)
    await relate(kit, world, viewer)
    await _login(kit, viewer.username)
    return viewer


@pytest.mark.parametrize(("name", "relate", "sees_setlist", "role"), CASES, ids=IDS)
async def test_reads_follow_the_access_rule(app_kit, name, relate, sees_setlist, role):
    kit = app_kit
    world = await _world(kit)
    await _viewer(kit, world, name, relate, role)
    client = kit.client

    # Every member lists, searches, opens and plays every piece.
    library = (await client.get("/api/v1/arrangements")).json()
    assert [item["id"] for item in library["items"]] == [world.piece]
    assert library["total"] == 1
    assert library["items"][0]["added_by"] == str(world.owner.id)
    assert library["items"][0]["added_by_username"] == "owner"
    composers = {facet["value"]: facet["count"] for facet in library["facets"]["composer"]}
    assert composers == {"Owner Composer": 1}
    searched = (await client.get("/api/v1/arrangements", params={"q": "trio"})).json()
    assert searched["total"] == 1

    detail = await client.get(f"/api/v1/arrangements/{world.piece}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["added_by_username"] == "owner"
    for gone in ("owner_id", "owner_username", "groups", "people"):
        assert gone not in detail.json()
    # The piece's setlists only name setlists the viewer can see.
    assert [ref["id"] for ref in detail.json()["setlists"]] == (
        [world.setlist] if sees_setlist else []
    )

    pdf = await client.get(f"/api/v1/parts/{world.part}/file")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    thumbnail = await client.get(f"/api/v1/parts/{world.part}/thumbnail")
    assert thumbnail.status_code == 200 or thumbnail.json()["detail"] != "part_not_found"

    setlists = (await client.get("/api/v1/setlists")).json()
    assert ([setlist["id"] for setlist in setlists] == [world.setlist]) is sees_setlist
    setlist = await client.get(f"/api/v1/setlists/{world.setlist}")
    assert setlist.status_code == (200 if sees_setlist else 404)
    if sees_setlist:
        # Every entry is available to everyone who sees the setlist.
        entry = setlist.json()["items"][0]
        assert entry["available"] is True
        assert entry["arrangement_id"] == world.piece


@pytest.mark.parametrize(("name", "relate", "sees_setlist", "role"), CASES, ids=IDS)
async def test_writes_follow_the_access_rule(app_kit, name, relate, sees_setlist, role):
    kit = app_kit
    world = await _world(kit)
    viewer = await _viewer(kit, world, name, relate, role)
    client = kit.client
    manages = viewer.id == world.owner.id

    # Any member edits a piece and adds or removes its parts.
    edit = await client.patch(
        f"/api/v1/arrangements/{world.piece}", json={"notes": f"edited by {name}"}
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["notes"] == f"edited by {name}"
    add_part = await client.post(
        f"/api/v1/arrangements/{world.piece}/parts",
        files={"file": ("part.pdf", make_pdf(pages=1), "application/pdf")},
        data={"instrument": "Cello"},
    )
    assert add_part.status_code == 201, add_part.text

    # Any piece goes on one's own setlist.
    own = (await client.post("/api/v1/setlists", json={"name": "Mine"})).json()["id"]
    append = await client.post(
        f"/api/v1/setlists/{own}/items", json={"arrangement_id": world.piece}
    )
    assert append.status_code == 201, append.text

    # Changing the owner's setlist: owner only; others get 403 if they
    # can see it, 404 if they can't.
    rename = await client.patch(f"/api/v1/setlists/{world.setlist}", json={"name": "Renamed"})
    assert rename.status_code == (200 if manages else 403 if sees_setlist else 404), rename.text

    delete_part = await client.delete(f"/api/v1/arrangements/{world.piece}/parts/{world.part}")
    assert delete_part.status_code == 204, delete_part.text

    # Deleting the piece is gone for everyone: admins only.
    delete_piece = await client.delete(f"/api/v1/arrangements/{world.piece}")
    if role == UserRole.ADMIN:
        assert delete_piece.status_code == 204, delete_piece.text
    else:
        assert (delete_piece.status_code, delete_piece.json()["detail"]) == (403, "admin_required")


async def test_a_member_who_added_nothing_sees_every_piece(app_kit):
    kit = app_kit
    await _user(kit, "alice")
    await _user(kit, "bob")
    await _user(kit, "carol")
    await _login(kit, "alice")
    alices, _ = await _upload(kit, "Alice's piece")
    await _login(kit, "bob")
    bobs, _ = await _upload(kit, "Bob's piece")

    await _login(kit, "carol")
    assert await _ids(kit) == {alices, bobs}
    assert await _ids(kit, scope="all") == {alices, bobs}
    # "Added by me" is empty for someone who added nothing.
    assert await _ids(kit, scope="mine") == set()
    for piece in (alices, bobs):
        assert (await kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 200

    # scope=mine is what the viewer added, nothing else.
    await _login(kit, "bob")
    assert await _ids(kit, scope="mine") == {bobs}
    # Gone filters are ignored, not errors.
    assert await _ids(kit, shared_by=str(uuid.uuid4())) == {alices, bobs}
    assert await _ids(kit, group=str(uuid.uuid4())) == {alices, bobs}


async def test_a_deleted_piece_shows_as_deleted_to_everyone_on_the_setlist(app_kit):
    """An admin deletes a piece on a shared setlist: its entry stays, with the
    title and who deleted it, for the owner and the audience alike; the
    setlist's owner is told."""
    kit = app_kit
    owner = await _user(kit, "owner")
    await _user(kit, "admin", UserRole.ADMIN)
    audience = await _user(kit, "audience")
    await _login(kit, "owner")
    piece, _ = await _upload(kit, "Doomed piece")
    setlist = await _setlist(kit, "Recital", piece)
    await share_setlist(kit, setlist, user_id=audience.id)

    await _login(kit, "admin")
    r = await kit.client.delete(f"/api/v1/arrangements/{piece}")
    assert r.status_code == 204, r.text

    for viewer in ("owner", "audience"):
        await _login(kit, viewer)
        [entry] = (await kit.client.get(f"/api/v1/setlists/{setlist}")).json()["items"]
        assert (entry["available"], entry["removed"], entry["title"], entry["removed_by"]) == (
            False,
            "deleted",
            "Doomed piece",
            "admin",
        ), viewer
        assert entry["arrangement_id"] is None and entry["effective_part_id"] is None

    async with kit.sessionmaker() as s:
        rows = (await s.execute(select(Notification.user_id, Notification.kind))).all()
    assert (owner.id, "setlist_piece_deleted") in [(user_id, str(kind)) for user_id, kind in rows]
    assert {user_id for user_id, kind in rows if str(kind) == "setlist_piece_deleted"} == {owner.id}


async def test_reordering_keeps_who_added_each_piece(app_kit):
    kit = app_kit
    owner = await _user(kit, "owner")
    await _login(kit, "owner")
    own, _ = await _upload(kit, "Own piece")
    setlist = await _setlist(kit, "Recital", own)
    contributor = await _user(kit, "contributor")
    await _login(kit, "contributor")
    contributed, _ = await _upload(kit, "Contributed piece")
    async with kit.sessionmaker() as s:
        s.add(
            SetlistItem(
                setlist_id=setlist, position=1, arrangement_id=contributed, added_by=contributor.id
            )
        )
        await s.commit()

    await _login(kit, "owner")
    loaded = (await kit.client.get(f"/api/v1/setlists/{setlist}")).json()["items"]
    own_entry, contributed_entry = (entry["id"] for entry in loaded)
    r = await kit.client.put(
        f"/api/v1/setlists/{setlist}/items",
        json={"entries": [{"id": contributed_entry}, {"id": own_entry}, {"arrangement_id": own}]},
    )
    assert r.status_code == 200, r.text
    assert [entry["id"] for entry in r.json()["items"][:2]] == [contributed_entry, own_entry]
    async with kit.sessionmaker() as s:
        rows = (
            await s.execute(
                select(SetlistItem.arrangement_id, SetlistItem.added_by)
                .where(SetlistItem.setlist_id == setlist)
                .order_by(SetlistItem.position)
            )
        ).all()
    assert [(str(arrangement), adder) for arrangement, adder in rows] == [
        (contributed, contributor.id),
        (own, owner.id),
        (own, owner.id),  # a new copy is credited to the editor
    ]

    # The old body shape (every entry as a new piece) is refused rather than
    # re-crediting every piece to the editor.
    r = await kit.client.put(
        f"/api/v1/setlists/{setlist}/items", json={"items": [{"arrangement_id": contributed}]}
    )
    assert r.status_code == 422


async def test_saving_entries_by_id(app_kit):
    """Existing entries come back by id; an unknown or repeated id is
    refused, and leaving one out removes it."""
    kit = app_kit
    await _user(kit, "owner")
    await _login(kit, "owner")
    first, _ = await _upload(kit, "First piece")
    second, _ = await _upload(kit, "Second piece")
    setlist = await _setlist(kit, "Recital", first, second)
    one, two = (await kit.client.get(f"/api/v1/setlists/{setlist}")).json()["items"]

    url = f"/api/v1/setlists/{setlist}/items"
    r = await kit.client.put(url, json={"entries": [{"id": two["id"]}, {"id": one["id"]}]})
    assert r.status_code == 200, r.text
    assert [entry["id"] for entry in r.json()["items"]] == [two["id"], one["id"]]

    r = await kit.client.put(url, json={"entries": [{"id": str(uuid.uuid4())}]})
    assert (r.status_code, r.json()["detail"]) == (422, "item_not_found")
    r = await kit.client.put(url, json={"entries": [{"id": one["id"]}, {"id": one["id"]}]})
    assert (r.status_code, r.json()["detail"]) == (422, "duplicate_item")

    r = await kit.client.put(url, json={"entries": [{"id": one["id"]}]})
    assert [entry["title"] for entry in r.json()["items"]] == ["First piece"]
