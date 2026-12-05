"""Share dialog backend (openclef#84): pieces shared with one person, how a
viewer has access, and asking the owner to share."""
from __future__ import annotations

import json

from sqlalchemy import select

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.sharing import ArrangementUserShare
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


def _ok(r, *codes):
    assert r.status_code in (codes or (200, 201, 202, 204)), r.text
    return r.json() if r.content else None


async def _upload(kit, title) -> str:
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(), "application/pdf")},
        data={"metadata": json.dumps({"title": title})},
    )
    return _ok(r)["arrangement"]["id"]


async def _share(kit, piece, *, groups=(), people=None):
    body = {"group_ids": list(groups)}
    if people is not None:
        body["user_ids"] = [str(p) for p in people]
    return await kit.client.put(f"/api/v1/arrangements/{piece}/shares", json=body)


async def _titles(kit, **params):
    body = _ok(await kit.client.get("/api/v1/arrangements", params=params))
    return [item["title"] for item in body["items"]]


async def _kinds(kit):
    return [n["kind"] for n in _ok(await kit.client.get("/api/v1/notifications"))["items"]]


async def _reasons(kit, path):
    body = _ok(await kit.client.get(path))
    return body["owner"]["username"], [(r["kind"], r["name"], r["permission"]) for r in body["reasons"]]


# --- Pieces with people -------------------------------------------------


async def test_share_a_piece_with_one_person(app_kit):
    owner = await _user(app_kit, "owner")
    friend = await _user(app_kit, "friend")
    await _user(app_kit, "stranger")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Ave Verum")
    detail = _ok(await _share(app_kit, piece, people=[friend.id]))
    assert detail["people"] == [{"id": str(friend.id), "username": "friend"}]

    await _as(app_kit, "friend")
    assert await _titles(app_kit) == ["Ave Verum"]
    assert await _titles(app_kit, shared_by=str(owner.id)) == ["Ave Verum"]
    _ok(await app_kit.client.get(f"/api/v1/arrangements/{piece}"))
    # Only the owner sees who it's shared with.
    assert _ok(await app_kit.client.get(f"/api/v1/arrangements/{piece}"))["people"] == []
    assert await _kinds(app_kit) == ["piece_shared"]

    await _as(app_kit, "stranger")
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 404

    # Saving groups alone (an older client) leaves the people as they were.
    await _as(app_kit, "owner")
    _ok(await _share(app_kit, piece))
    await _as(app_kit, "friend")
    assert await _titles(app_kit) == ["Ave Verum"]

    await _as(app_kit, "owner")
    _ok(await _share(app_kit, piece, people=[]))
    await _as(app_kit, "friend")
    assert await _titles(app_kit) == []
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 404
    assert await _kinds(app_kit) == ["piece_unshared", "piece_shared"]


async def test_bad_people_are_refused(app_kit):
    owner = await _user(app_kit, "owner")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Solo")
    assert (await _share(app_kit, piece, people=[owner.id])).status_code == 422
    assert (await _share(app_kit, piece, people=["00000000-0000-0000-0000-000000000001"])).status_code == 422


# --- How you have access ------------------------------------------------


async def test_access_reasons_name_each_route_and_only_the_viewers(app_kit):
    owner = await _user(app_kit, "owner")
    viewer = await _user(app_kit, "viewer")
    other = await _user(app_kit, "other")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Lux Aurumque")
    group = _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Choir"}))["id"]
    _ok(await app_kit.client.post(f"/api/v1/groups/{group}/members", json={"user_id": str(viewer.id)}))
    secret = _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Secret"}))["id"]
    _ok(await app_kit.client.post(f"/api/v1/groups/{secret}/members", json={"user_id": str(other.id)}))
    _ok(await _share(app_kit, piece, groups=[group, secret], people=[viewer.id, other.id]))
    setlist = _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Concert"}))["id"]
    _ok(await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": piece}))
    _ok(await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/shares", json={"user_id": str(viewer.id), "permission": "contribute"}
    ))
    _ok(await app_kit.client.post("/api/v1/partners", json={"user_id": str(viewer.id)}))

    await _as(app_kit, "viewer")
    owner_name, reasons = await _reasons(app_kit, f"/api/v1/arrangements/{piece}/access")
    assert owner_name == "owner"
    # Every route, and never the Secret group or who else has it.
    assert reasons == [
        ("library", None, None),
        ("group", "Choir", None),
        ("direct", None, None),
        ("setlist", "Concert", None),
    ]
    _, setlist_reasons = await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access")
    assert setlist_reasons == [("library", None, None), ("direct", None, "contribute")]

    await _as(app_kit, "owner")
    assert (await _reasons(app_kit, f"/api/v1/arrangements/{piece}/access"))[1] == [("owner", None, None)]
    assert owner.id


async def test_reasons_appear_exactly_when_the_piece_is_visible(app_kit):
    await _user(app_kit, "owner")
    viewer = await _user(app_kit, "viewer")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Nocturne")
    await _as(app_kit, "viewer")
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}/access")).status_code == 404
    await _as(app_kit, "owner")
    _ok(await _share(app_kit, piece, people=[viewer.id]))
    await _as(app_kit, "viewer")
    assert (await _reasons(app_kit, f"/api/v1/arrangements/{piece}/access"))[1] == [("direct", None, None)]


async def test_admin_sees_nothing_extra(app_kit):
    await _user(app_kit, "owner")
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Private")
    await _as(app_kit, "boss")
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}/access")).status_code == 404


# --- Share requests -----------------------------------------------------


async def test_ask_approve_flow_for_a_piece(app_kit):
    await _user(app_kit, "owner")
    asker = await _user(app_kit, "asker")
    target = await _user(app_kit, "target")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Ave Maria")
    _ok(await _share(app_kit, piece, people=[asker.id]))

    await _as(app_kit, "asker")
    ask = {"arrangement_id": piece, "user_id": str(target.id)}
    _ok(await app_kit.client.post("/api/v1/share-requests", json=ask), 202)
    _ok(await app_kit.client.post("/api/v1/share-requests", json=ask), 202)  # once is enough
    # Only the owner sees requests.
    assert (await app_kit.client.get("/api/v1/share-requests", params={"arrangement_id": piece})).status_code == 403

    await _as(app_kit, "target")
    assert await _kinds(app_kit) == []  # nothing until approved

    await _as(app_kit, "owner")
    assert (await _kinds(app_kit)) == ["share_requested"]
    pending = _ok(await app_kit.client.get("/api/v1/share-requests", params={"arrangement_id": piece}))
    assert [(p["requester"]["username"], p["target"]["username"]) for p in pending] == [("asker", "target")]
    _ok(await app_kit.client.post(f"/api/v1/share-requests/{pending[0]['id']}/approve", json={}), 204)
    assert _ok(await app_kit.client.get("/api/v1/share-requests", params={"arrangement_id": piece})) == []

    await _as(app_kit, "target")
    assert await _titles(app_kit) == ["Ave Maria"]
    assert await _kinds(app_kit) == ["piece_shared"]
    await _as(app_kit, "asker")
    assert (await _kinds(app_kit))[0] == "share_request_approved"


async def test_decline_and_setlist_permission(app_kit):
    await _user(app_kit, "owner")
    asker = await _user(app_kit, "asker")
    target = await _user(app_kit, "target")
    await _as(app_kit, "owner")
    setlist = _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Gig"}))["id"]
    _ok(await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/shares", json={"user_id": str(asker.id), "permission": "view"}
    ))
    await _as(app_kit, "asker")
    _ok(await app_kit.client.post("/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(target.id)}), 202)

    await _as(app_kit, "owner")
    [request] = _ok(await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist}))
    # Someone else can't answer it.
    await _as(app_kit, "asker")
    assert (await app_kit.client.post(f"/api/v1/share-requests/{request['id']}/decline")).status_code == 403
    await _as(app_kit, "owner")
    _ok(await app_kit.client.post(
        f"/api/v1/share-requests/{request['id']}/approve", json={"permission": "contribute"}
    ), 204)
    await _as(app_kit, "target")
    assert (await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access"))[1] == [("direct", None, "contribute")]

    # Another request, declined: no access, the asker hears.
    other = await _user(app_kit, "other")
    await _as(app_kit, "asker")
    _ok(await app_kit.client.post("/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(other.id)}), 202)
    await _as(app_kit, "owner")
    [request] = _ok(await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist}))
    _ok(await app_kit.client.post(f"/api/v1/share-requests/{request['id']}/decline"), 204)
    await _as(app_kit, "other")
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).status_code == 404
    await _as(app_kit, "asker")
    assert (await _kinds(app_kit))[0] == "share_request_declined"


async def test_who_may_ask_and_for_whom(app_kit):
    owner = await _user(app_kit, "owner")
    asker = await _user(app_kit, "asker")
    await _user(app_kit, "outsider")
    target = await _user(app_kit, "target")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Hymn")
    _ok(await _share(app_kit, piece, people=[asker.id, target.id]))

    # Someone who can't see it gets the usual 404.
    await _as(app_kit, "outsider")
    r = await app_kit.client.post("/api/v1/share-requests", json={"arrangement_id": piece, "user_id": str(target.id)})
    assert r.status_code == 404

    await _as(app_kit, "asker")
    # Not for yourself or the owner; neither item nor both.
    for body in (
        {"arrangement_id": piece, "user_id": str(asker.id)},
        {"arrangement_id": piece, "user_id": str(owner.id)},
        {"user_id": str(target.id)},
    ):
        assert (await app_kit.client.post("/api/v1/share-requests", json=body)).status_code == 422, body
    # Asking for someone who already has it is accepted all the same.
    _ok(await app_kit.client.post(
        "/api/v1/share-requests", json={"arrangement_id": piece, "user_id": str(target.id)}
    ), 202)
    await _as(app_kit, "owner")
    assert (await app_kit.client.post(
        "/api/v1/share-requests", json={"arrangement_id": piece, "user_id": str(asker.id)}
    )).status_code == 422


# --- Account deletion ---------------------------------------------------


async def test_piece_shared_with_one_person_passes_to_them(app_kit):
    await _user(app_kit, "admin", role=UserRole.ADMIN)
    leaver = await _user(app_kit, "leaver")
    heir = await _user(app_kit, "heir")
    await _as(app_kit, "leaver")
    piece = await _upload(app_kit, "Keepsake")
    _ok(await _share(app_kit, piece, people=[heir.id]))

    await _as(app_kit, "admin")
    plan = _ok(await app_kit.client.get(f"/api/v1/users/{leaver.id}/deletion-plan"))
    [kept] = plan["arrangements"]
    assert kept["seen_by"] == ["person"] and kept["suggested_owner"]["username"] == "heir"
    _ok(await app_kit.client.delete(f"/api/v1/users/{leaver.id}"))

    await _as(app_kit, "heir")
    assert await _titles(app_kit, scope="mine") == ["Keepsake"]
    async with app_kit.sessionmaker() as s:
        assert (await s.execute(select(ArrangementUserShare))).all() == []


# --- Requesting access from a setlist entry -----------------------------


async def test_request_access_to_a_piece_on_a_shared_setlist(app_kit):
    """Dad adds Michael's piece to his own shared setlist; the person it's
    shared with can't open the piece and asks its owner for access."""
    owner = await _user(app_kit, "owner")
    dad = await _user(app_kit, "dad")
    friend = await _user(app_kit, "friend")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "What Child Is This")
    _ok(await _share(app_kit, piece, people=[dad.id]))

    await _as(app_kit, "dad")
    setlist = _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Church"}))["id"]
    _ok(await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/shares", json={"user_id": str(friend.id), "permission": "view"}
    ))
    detail = _ok(await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": piece}))
    entry = detail["items"][0]["id"]

    await _as(app_kit, "friend")
    [seen] = _ok(await app_kit.client.get(f"/api/v1/setlists/{setlist}"))["items"]
    assert seen["available"] is False and seen["title"] is None
    url = f"/api/v1/setlists/{setlist}/items/{entry}/request-access"
    _ok(await app_kit.client.post(url), 202)
    _ok(await app_kit.client.post(url), 202)  # once is enough

    await _as(app_kit, "owner")
    notes = _ok(await app_kit.client.get("/api/v1/notifications"))["items"]
    assert [(n["kind"], n["actor_name"], n["arrangement"]["name"], n["setlist"]) for n in notes][:1] == [
        ("share_requested", "friend", "What Child Is This", None)
    ]
    [request] = _ok(await app_kit.client.get("/api/v1/share-requests", params={"arrangement_id": piece}))
    assert request["requester"]["username"] == request["target"]["username"] == "friend"
    _ok(await app_kit.client.post(f"/api/v1/share-requests/{request['id']}/approve", json={}), 204)

    await _as(app_kit, "friend")
    [seen] = _ok(await app_kit.client.get(f"/api/v1/setlists/{setlist}"))["items"]
    assert seen["available"] is True and seen["title"] == "What Child Is This"
    # One notification for the access, not "approved" plus "shared".
    kinds = [n["kind"] for n in _ok(await app_kit.client.get("/api/v1/notifications"))["items"]]
    assert kinds[0] == "piece_shared" and "share_request_approved" not in kinds
    assert owner.id


async def test_request_access_reveals_nothing(app_kit):
    await _user(app_kit, "owner")
    dad = await _user(app_kit, "dad")
    friend = await _user(app_kit, "friend")
    await _user(app_kit, "stranger")
    await _as(app_kit, "owner")
    piece = await _upload(app_kit, "Hymn")
    _ok(await _share(app_kit, piece, people=[dad.id]))
    await _as(app_kit, "dad")
    setlist = _ok(await app_kit.client.post("/api/v1/setlists", json={"name": "Church"}))["id"]
    _ok(await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/shares", json={"user_id": str(friend.id), "permission": "view"}
    ))
    entry = _ok(await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": piece}))["items"][0]["id"]

    # Someone who can't see the setlist: not found.
    await _as(app_kit, "stranger")
    assert (await app_kit.client.post(f"/api/v1/setlists/{setlist}/items/{entry}/request-access")).status_code == 404

    # After the piece is deleted, asking still answers 202 and does nothing.
    await _as(app_kit, "owner")
    _ok(await app_kit.client.delete(f"/api/v1/arrangements/{piece}"))
    await _as(app_kit, "friend")
    _ok(await app_kit.client.post(f"/api/v1/setlists/{setlist}/items/{entry}/request-access"), 202)
    await _as(app_kit, "owner")
    assert "share_requested" not in [n["kind"] for n in _ok(await app_kit.client.get("/api/v1/notifications"))["items"]]

