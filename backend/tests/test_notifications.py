"""Notifications (openclef#83): written by sharing changes, read through
the bell's API. Everything goes through the real endpoints."""
from __future__ import annotations

import json

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.user import User
from tests.pdf_fixtures import make_pdf

PASSWORD = "hunter2hunter2"


async def _user(kit, username, role=UserRole.USER) -> User:
    async with kit.sessionmaker() as s:
        user = User(username=username, password_hash=hash_password(PASSWORD), role=role)
        s.add(user)
        await s.commit()
        return user


async def _as(kit, username):
    r = await kit.client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200


async def _ok(response, status=(200, 201, 204)):
    assert response.status_code in status, response.text
    return response.json() if response.status_code != 204 else None


async def _upload(kit, title) -> str:
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(), "application/pdf")},
        data={"metadata": json.dumps({"title": title})},
    )
    return (await _ok(r))["arrangement"]["id"]


async def _inbox(kit, username) -> list[tuple]:
    """(kind, actor, piece, setlist, group, data) for `username`, newest first."""
    await _as(kit, username)
    body = await _ok(await kit.client.get("/api/v1/notifications"))
    return [
        (
            n["kind"],
            n["actor_name"],
            n["arrangement"]["name"] if n["arrangement"] else None,
            n["setlist"]["name"] if n["setlist"] else None,
            n["group"]["name"] if n["group"] else None,
            n["data"],
        )
        for n in body["items"]
    ]


async def _kinds(kit, username) -> list[str]:
    return [n[0] for n in await _inbox(kit, username)]


async def test_library_shared_and_unshared(app_kit):
    await _user(app_kit, "sharer")
    partner = await _user(app_kit, "partner")
    await _as(app_kit, "sharer")
    await _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(partner.id)}))
    await _ok(await app_kit.client.delete(f"/api/v1/partners/{partner.id}"))

    assert await _inbox(app_kit, "partner") == [
        ("library_unshared", "sharer", None, None, None, None),
        ("library_shared", "sharer", None, None, None, None),
    ]
    # Never the person who made the change.
    assert await _kinds(app_kit, "sharer") == []


async def test_group_and_piece_sharing(app_kit):
    await _user(app_kit, "owner")
    alto = await _user(app_kit, "alto")
    tenor = await _user(app_kit, "tenor")
    await _as(app_kit, "owner")
    group = (await _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Choir"})))["id"]
    for member in (alto, tenor):
        await _ok(await app_kit.client.post(f"/api/v1/groups/{group}/members", json={"user_id": str(member.id)}))
    piece = await _upload(app_kit, "Ave Verum")
    await _ok(await app_kit.client.put(f"/api/v1/arrangements/{piece}/shares", json={"group_ids": [group]}))
    # Saving the same set again changes nothing and says nothing.
    await _ok(await app_kit.client.put(f"/api/v1/arrangements/{piece}/shares", json={"group_ids": [group]}))
    await _ok(await app_kit.client.put(f"/api/v1/arrangements/{piece}/shares", json={"group_ids": []}))

    assert await _inbox(app_kit, "alto") == [
        ("piece_unshared", "owner", "Ave Verum", None, "Choir", None),
        ("piece_shared", "owner", "Ave Verum", None, "Choir", None),
        ("group_added", "owner", None, None, "Choir", None),
    ]
    assert await _kinds(app_kit, "owner") == []

    # A member leaving tells the owner; a member removed is told.
    await _as(app_kit, "tenor")
    await _ok(await app_kit.client.delete(f"/api/v1/groups/{group}/members/{tenor.id}"))
    await _as(app_kit, "owner")
    await _ok(await app_kit.client.delete(f"/api/v1/groups/{group}/members/{alto.id}"))
    assert await _inbox(app_kit, "owner") == [("group_left", "tenor", None, None, "Choir", None)]
    assert (await _kinds(app_kit, "alto"))[0] == "group_removed"


async def test_group_deleted_tells_its_members(app_kit):
    await _user(app_kit, "owner")
    member = await _user(app_kit, "member")
    await _as(app_kit, "owner")
    group = (await _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Trio"})))["id"]
    await _ok(await app_kit.client.post(f"/api/v1/groups/{group}/members", json={"user_id": str(member.id)}))
    await _ok(await app_kit.client.delete(f"/api/v1/groups/{group}"))
    await _as(app_kit, "member")
    items = (await _ok(await app_kit.client.get("/api/v1/notifications")))["items"]
    assert items[0]["kind"] == "group_deleted"
    # The name stays; the link goes with the group.
    assert items[0]["group"] == {"id": None, "name": "Trio"}
    assert await _kinds(app_kit, "owner") == []


async def test_setlist_shares(app_kit):
    await _user(app_kit, "owner")
    friend = await _user(app_kit, "friend")
    await _as(app_kit, "owner")
    setlist = (await _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Recital"})))["id"]
    shares = await _ok(
        await app_kit.client.post(
            f"/api/v1/setlists/{setlist}/shares", json={"user_id": str(friend.id), "permission": "view"}
        )
    )
    share = shares[0]["id"]
    await _ok(await app_kit.client.patch(f"/api/v1/setlists/{setlist}/shares/{share}", json={"permission": "view"}))
    await _ok(
        await app_kit.client.patch(f"/api/v1/setlists/{setlist}/shares/{share}", json={"permission": "contribute"})
    )
    await _ok(await app_kit.client.delete(f"/api/v1/setlists/{setlist}/shares/{share}"))
    # A dry run is only a question.
    await _ok(
        await app_kit.client.post(
            f"/api/v1/setlists/{setlist}/shares?dry_run=true", json={"user_id": str(friend.id), "permission": "view"}
        )
    )
    assert await _inbox(app_kit, "friend") == [
        ("setlist_unshared", "owner", None, "Recital", None, None),
        ("setlist_access_changed", "owner", None, "Recital", None, {"permission": "contribute"}),
        ("setlist_shared", "owner", None, "Recital", None, {"permission": "view"}),
    ]


async def test_setlist_shared_with_a_group_tells_its_members(app_kit):
    await _user(app_kit, "owner")
    member = await _user(app_kit, "member")
    await _as(app_kit, "owner")
    group = (await _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Band"})))["id"]
    await _ok(await app_kit.client.post(f"/api/v1/groups/{group}/members", json={"user_id": str(member.id)}))
    setlist = (await _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Gig"})))["id"]
    await _ok(
        await app_kit.client.post(f"/api/v1/setlists/{setlist}/shares", json={"group_id": group, "permission": "view"})
    )
    assert (await _inbox(app_kit, "member"))[0] == ("setlist_shared", "owner", None, "Gig", "Band", {"permission": "view"})
    assert await _kinds(app_kit, "owner") == []


async def test_deleted_piece_tells_setlist_owners_who_could_see_it(app_kit):
    await _user(app_kit, "composer")
    fan = await _user(app_kit, "fan")
    await _as(app_kit, "composer")
    await _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(fan.id)}))
    piece = await _upload(app_kit, "Nocturne")
    await _as(app_kit, "fan")
    setlist = (await _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Evening"})))["id"]
    await _ok(await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": piece}))
    await _as(app_kit, "composer")
    await _ok(await app_kit.client.delete(f"/api/v1/arrangements/{piece}"))
    assert (await _inbox(app_kit, "fan"))[0] == ("setlist_piece_deleted", "composer", "Nocturne", "Evening", None, None)


async def test_deleted_piece_says_nothing_to_owners_who_never_saw_it(app_kit):
    await _user(app_kit, "composer")
    fan = await _user(app_kit, "fan")
    await _as(app_kit, "composer")
    await _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(fan.id)}))
    piece = await _upload(app_kit, "Secret Sketch")
    await _as(app_kit, "fan")
    setlist = (await _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Evening"})))["id"]
    await _ok(await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": piece}))
    # The library share ends: the fan's entry is now one they can't open.
    await _as(app_kit, "composer")
    await _ok(await app_kit.client.delete(f"/api/v1/partners/{fan.id}"))
    await _ok(await app_kit.client.delete(f"/api/v1/arrangements/{piece}"))
    assert "setlist_piece_deleted" not in await _kinds(app_kit, "fan")


async def test_account_deletion_tells_the_new_owner(app_kit):
    await _user(app_kit, "admin", role=UserRole.ADMIN)
    leaver = await _user(app_kit, "leaver")
    heir = await _user(app_kit, "heir")
    await _as(app_kit, "leaver")
    await _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(heir.id)}))
    await _upload(app_kit, "Hand-me-down")
    await _as(app_kit, "admin")
    await _ok(await app_kit.client.delete(f"/api/v1/users/{leaver.id}"))
    assert (await _inbox(app_kit, "heir"))[0] == (
        "items_transferred", "leaver", None, None, None, {"pieces": 1, "setlists": 0, "groups": 0},
    )
    assert await _kinds(app_kit, "admin") == []


async def test_read_dismiss_and_clear(app_kit):
    await _user(app_kit, "sharer")
    partner = await _user(app_kit, "partner")
    other = await _user(app_kit, "other")
    await _as(app_kit, "sharer")
    for _ in range(3):
        await _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(partner.id)}))
        await _ok(await app_kit.client.delete(f"/api/v1/partners/{partner.id}"))
    await _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(other.id)}))

    await _as(app_kit, "partner")
    assert (await _ok(await app_kit.client.get("/api/v1/notifications/unread"))) == {"unread": 6}
    body = await _ok(await app_kit.client.get("/api/v1/notifications", params={"limit": 4}))
    assert len(body["items"]) == 4 and body["total"] == 6 and body["unread"] == 6
    shown = [n["id"] for n in body["items"]]
    assert (await _ok(await app_kit.client.post("/api/v1/notifications/read", json={"ids": shown}))) == {"unread": 2}

    # Dismiss one; someone else can't dismiss yours.
    await _ok(await app_kit.client.delete(f"/api/v1/notifications/{shown[0]}"))
    await _as(app_kit, "other")
    theirs = await app_kit.client.delete(f"/api/v1/notifications/{shown[1]}")
    assert theirs.status_code == 404
    assert (await _ok(await app_kit.client.post("/api/v1/notifications/read", json={"ids": shown}))) == {"unread": 1}

    # Clear all up to the newest shown leaves nothing older behind.
    await _as(app_kit, "partner")
    newest = (await _ok(await app_kit.client.get("/api/v1/notifications")))["items"][0]["created_at"]
    await _ok(await app_kit.client.delete("/api/v1/notifications", params={"up_to": newest}))
    assert (await _ok(await app_kit.client.get("/api/v1/notifications")))["total"] == 0
    # Other people's stay.
    await _as(app_kit, "other")
    assert (await _ok(await app_kit.client.get("/api/v1/notifications")))["total"] == 1


async def test_needs_login(app_kit):
    assert (await app_kit.client.get("/api/v1/notifications")).status_code == 401
    assert (await app_kit.client.get("/api/v1/notifications/unread")).status_code == 401
