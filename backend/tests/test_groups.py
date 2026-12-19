"""Groups: members, and the group page (openclef#63). Groups are for sharing
setlists (test_setlist_shares); pieces need no sharing, since the library is
shared (openclef#85). These tests drive the API.
"""

from __future__ import annotations

import pytest

from openclef.models.enums import UserRole
from tests.test_access import _login, _user


async def _group(kit, name="Choir") -> dict:
    r = await kit.client.post("/api/v1/groups", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


async def _add(kit, group, member) -> None:
    r = await kit.client.post(
        f"/api/v1/groups/{group['id']}/members", json={"user_id": str(member.id)}
    )
    assert r.status_code == 201, r.text


async def _choir(kit):
    """Alice owns the Choir with Bob in it; Carol is outside."""
    alice = await _user(kit, "alice")
    bob = await _user(kit, "bob")
    carol = await _user(kit, "carol")
    await _login(kit, "alice")
    choir = await _group(kit)
    await _add(kit, choir, bob)
    return alice, bob, carol, choir


# --- the group itself ------------------------------------------------------


@pytest.mark.asyncio
async def test_creator_owns_and_belongs(app_kit):
    alice, bob, _, choir = await _choir(app_kit)
    assert choir["owner"] == {"id": str(alice.id), "username": "alice"}
    r = await app_kit.client.get("/api/v1/groups")
    [listed] = r.json()
    assert listed["name"] == "Choir"
    assert [m["username"] for m in listed["members"]] == ["alice", "bob"]

    # A member sees the group too.
    await _login(app_kit, "bob")
    assert [g["id"] for g in (await app_kit.client.get("/api/v1/groups")).json()] == [choir["id"]]


@pytest.mark.asyncio
async def test_names_are_trimmed_and_required(app_kit):
    await _user(app_kit, "alice")
    await _login(app_kit, "alice")
    assert (await _group(app_kit, "  Band  "))["name"] == "Band"
    for name in ["", "   ", "x" * 101]:
        r = await app_kit.client.post("/api/v1/groups", json={"name": name})
        assert r.status_code == 422, name
    # Duplicate names are fine.
    await _group(app_kit, "Band")


@pytest.mark.asyncio
async def test_only_the_owner_manages(app_kit):
    alice, bob, carol, choir = await _choir(app_kit)
    gid = choir["id"]
    r = await app_kit.client.post(f"/api/v1/groups/{gid}/members", json={"user_id": str(bob.id)})
    assert (r.status_code, r.json()["detail"]) == (409, "already_member")
    tombstone = await _user(app_kit, "__deleted__")
    r = await app_kit.client.post(
        f"/api/v1/groups/{gid}/members", json={"user_id": str(tombstone.id)}
    )
    assert (r.status_code, r.json()["detail"]) == (422, "user_not_found")
    r = await app_kit.client.patch(f"/api/v1/groups/{gid}", json={"name": "Chamber Choir"})
    assert r.json()["name"] == "Chamber Choir"
    r = await app_kit.client.delete(f"/api/v1/groups/{gid}/members/{alice.id}")
    assert (r.status_code, r.json()["detail"]) == (422, "owner_cannot_leave")

    # A member can see the group but not change it.
    await _login(app_kit, "bob")
    r = await app_kit.client.patch(f"/api/v1/groups/{gid}", json={"name": "Mine now"})
    assert (r.status_code, r.json()["detail"]) == (403, "not_group_owner")
    r = await app_kit.client.post(f"/api/v1/groups/{gid}/members", json={"user_id": str(carol.id)})
    assert r.status_code == 403
    r = await app_kit.client.delete(f"/api/v1/groups/{gid}")
    assert r.status_code == 403

    # To an outsider, including an admin, the group doesn't exist.
    await _user(app_kit, "admin", role=UserRole.ADMIN)
    for outsider in ["carol", "admin"]:
        await _login(app_kit, outsider)
        assert (await app_kit.client.get("/api/v1/groups")).json() == []
        r = await app_kit.client.patch(f"/api/v1/groups/{gid}", json={"name": "x"})
        assert (r.status_code, r.json()["detail"]) == (404, "group_not_found")
        r = await app_kit.client.delete(f"/api/v1/groups/{gid}/members/{bob.id}")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_endpoints_need_sign_in(app_kit):
    r = await app_kit.client.get("/api/v1/groups")
    assert r.status_code == 401


# --- membership and setlists shared into the group ---------------------------


@pytest.mark.asyncio
async def test_removal_hides_the_group_and_its_setlists(app_kit):
    _, bob, _, choir = await _choir(app_kit)
    r = await app_kit.client.post("/api/v1/setlists", json={"name": "Choir set"})
    setlist = r.json()["id"]
    r = await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/shares", json={"group_id": choir["id"], "permission": "view"}
    )
    assert r.status_code == 201, r.text
    await _login(app_kit, "bob")
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).status_code == 200

    await _login(app_kit, "alice")
    r = await app_kit.client.delete(f"/api/v1/groups/{choir['id']}/members/{bob.id}")
    assert r.status_code == 204
    r = await app_kit.client.delete(f"/api/v1/groups/{choir['id']}/members/{bob.id}")
    assert (r.status_code, r.json()["detail"]) == (404, "member_not_found")
    await _login(app_kit, "bob")
    assert (await app_kit.client.get("/api/v1/groups")).json() == []
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).status_code == 404


@pytest.mark.asyncio
async def test_deleting_a_group_keeps_its_setlists(app_kit):
    _, bob, _, choir = await _choir(app_kit)
    r = await app_kit.client.post("/api/v1/setlists", json={"name": "Choir set"})
    setlist = r.json()["id"]
    r = await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/shares", json={"group_id": choir["id"], "permission": "view"}
    )
    assert r.status_code == 201, r.text
    r = await app_kit.client.delete(f"/api/v1/groups/{choir['id']}")
    assert r.status_code == 204
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).status_code == 200
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}/shares")).json() == []
    await _login(app_kit, "bob")
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).status_code == 404
