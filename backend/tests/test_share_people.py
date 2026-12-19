"""Share dialog backend for setlists (openclef#84, setlists only since #85):
how a viewer has access, and asking the owner to share. Pieces need neither:
the library is shared."""

from __future__ import annotations

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.user import User

PASSWORD = "hunter2hunter2"


async def _user(kit, username, role=UserRole.USER) -> User:
    async with kit.sessionmaker() as s:
        user = User(username=username, password_hash=hash_password(PASSWORD), role=role)
        s.add(user)
        await s.commit()
        return user


async def _as(kit, username):
    r = await kit.client.post(
        "/api/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert r.status_code == 200


def _ok(r, *codes):
    assert r.status_code in (codes or (200, 201, 202, 204)), r.text
    return r.json() if r.content else None


async def _kinds(kit):
    return [n["kind"] for n in _ok(await kit.client.get("/api/v1/notifications"))["items"]]


async def _reasons(kit, path):
    body = _ok(await kit.client.get(path))
    return body["owner"]["username"], [
        (r["kind"], r["name"], r["permission"]) for r in body["reasons"]
    ]


async def _setlist(kit, name="Concert") -> str:
    return _ok(await kit.client.post("/api/v1/setlists", json={"name": name}))["id"]


async def _share_with(kit, setlist, user, permission="view"):
    _ok(
        await kit.client.post(
            f"/api/v1/setlists/{setlist}/shares",
            json={"user_id": str(user.id), "permission": permission},
        )
    )


# --- How you have access ------------------------------------------------


async def test_access_reasons_name_each_route_and_only_the_viewers(app_kit):
    await _user(app_kit, "owner")
    viewer = await _user(app_kit, "viewer")
    other = await _user(app_kit, "other")
    await _as(app_kit, "owner")
    setlist = await _setlist(app_kit)
    group = _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Choir"}))["id"]
    _ok(
        await app_kit.client.post(
            f"/api/v1/groups/{group}/members", json={"user_id": str(viewer.id)}
        )
    )
    secret = _ok(await app_kit.client.post("/api/v1/groups", json={"name": "Secret"}))["id"]
    _ok(
        await app_kit.client.post(
            f"/api/v1/groups/{secret}/members", json={"user_id": str(other.id)}
        )
    )
    for target in (group, secret):
        _ok(
            await app_kit.client.post(
                f"/api/v1/setlists/{setlist}/shares",
                json={"group_id": target, "permission": "view"},
            )
        )
    await _share_with(app_kit, setlist, viewer, "contribute")

    await _as(app_kit, "viewer")
    owner_name, reasons = await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access")
    assert owner_name == "owner"
    # Every route, and never the Secret group or who else has it.
    assert reasons == [("direct", None, "contribute"), ("group", "Choir", "view")]

    await _as(app_kit, "owner")
    assert (await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access"))[1] == [
        ("owner", None, None)
    ]


async def test_reasons_appear_exactly_when_the_setlist_is_visible(app_kit):
    await _user(app_kit, "owner")
    viewer = await _user(app_kit, "viewer")
    await _as(app_kit, "owner")
    setlist = await _setlist(app_kit)
    await _as(app_kit, "viewer")
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}/access")).status_code == 404
    await _as(app_kit, "owner")
    await _share_with(app_kit, setlist, viewer)
    await _as(app_kit, "viewer")
    assert (await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access"))[1] == [
        ("direct", None, "view")
    ]


async def test_admin_sees_nothing_extra(app_kit):
    await _user(app_kit, "owner")
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _as(app_kit, "owner")
    setlist = await _setlist(app_kit, "Private")
    await _as(app_kit, "boss")
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}/access")).status_code == 404


# --- Share requests -----------------------------------------------------


async def test_ask_approve_flow_for_a_setlist(app_kit):
    await _user(app_kit, "owner")
    asker = await _user(app_kit, "asker")
    target = await _user(app_kit, "target")
    await _as(app_kit, "owner")
    setlist = await _setlist(app_kit, "Gig")
    await _share_with(app_kit, setlist, asker)

    await _as(app_kit, "asker")
    ask = {"setlist_id": setlist, "user_id": str(target.id)}
    _ok(await app_kit.client.post("/api/v1/share-requests", json=ask), 202)
    _ok(await app_kit.client.post("/api/v1/share-requests", json=ask), 202)  # once is enough
    # Only the owner sees requests.
    r = await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist})
    assert (r.status_code, r.json()["detail"]) == (403, "not_setlist_owner")

    await _as(app_kit, "target")
    assert await _kinds(app_kit) == []  # nothing until approved

    await _as(app_kit, "owner")
    assert (await _kinds(app_kit)) == ["share_requested"]
    pending = _ok(
        await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist})
    )
    assert [(p["requester"]["username"], p["target"]["username"]) for p in pending] == [
        ("asker", "target")
    ]
    _ok(
        await app_kit.client.post(f"/api/v1/share-requests/{pending[0]['id']}/approve", json={}),
        204,
    )
    assert (
        _ok(await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist}))
        == []
    )

    await _as(app_kit, "target")
    assert (await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access"))[1] == [
        ("direct", None, "view")
    ]
    assert await _kinds(app_kit) == ["setlist_shared"]
    await _as(app_kit, "asker")
    assert (await _kinds(app_kit))[0] == "share_request_approved"


async def test_decline_and_setlist_permission(app_kit):
    await _user(app_kit, "owner")
    asker = await _user(app_kit, "asker")
    target = await _user(app_kit, "target")
    await _as(app_kit, "owner")
    setlist = await _setlist(app_kit, "Gig")
    await _share_with(app_kit, setlist, asker)
    await _as(app_kit, "asker")
    _ok(
        await app_kit.client.post(
            "/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(target.id)}
        ),
        202,
    )

    await _as(app_kit, "owner")
    [request] = _ok(
        await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist})
    )
    # Someone else can't answer it.
    await _as(app_kit, "asker")
    r = await app_kit.client.post(f"/api/v1/share-requests/{request['id']}/decline")
    assert (r.status_code, r.json()["detail"]) == (403, "not_setlist_owner")
    await _as(app_kit, "owner")
    _ok(
        await app_kit.client.post(
            f"/api/v1/share-requests/{request['id']}/approve", json={"permission": "contribute"}
        ),
        204,
    )
    await _as(app_kit, "target")
    assert (await _reasons(app_kit, f"/api/v1/setlists/{setlist}/access"))[1] == [
        ("direct", None, "contribute")
    ]

    # Another request, declined: no access, the asker hears.
    other = await _user(app_kit, "other")
    await _as(app_kit, "asker")
    _ok(
        await app_kit.client.post(
            "/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(other.id)}
        ),
        202,
    )
    await _as(app_kit, "owner")
    [request] = _ok(
        await app_kit.client.get("/api/v1/share-requests", params={"setlist_id": setlist})
    )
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
    setlist = await _setlist(app_kit, "Hymns")
    await _share_with(app_kit, setlist, asker)
    await _share_with(app_kit, setlist, target)

    # Someone who can't see it gets the usual 404.
    await _as(app_kit, "outsider")
    r = await app_kit.client.post(
        "/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(target.id)}
    )
    assert r.status_code == 404

    await _as(app_kit, "asker")
    # Not for yourself or the owner; a setlist is required, and pieces are
    # no longer asked for (the library is shared).
    piece_body = {"arrangement_id": setlist, "user_id": str(target.id)}
    for body in (
        {"setlist_id": setlist, "user_id": str(asker.id)},
        {"setlist_id": setlist, "user_id": str(owner.id)},
        {"user_id": str(target.id)},
        piece_body,
    ):
        assert (
            await app_kit.client.post("/api/v1/share-requests", json=body)
        ).status_code == 422, body
    # Asking for someone who already has it is accepted all the same.
    _ok(
        await app_kit.client.post(
            "/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(target.id)}
        ),
        202,
    )
    await _as(app_kit, "owner")
    r = await app_kit.client.post(
        "/api/v1/share-requests", json={"setlist_id": setlist, "user_id": str(asker.id)}
    )
    assert (r.status_code, r.json()["detail"]) == (422, "you_are_the_owner")
