"""Page flows (openclef#86): your own play order for a part."""

from __future__ import annotations

import json

from openclef.auth.hashing import hash_password
from openclef.models.user import User
from tests.pdf_fixtures import make_pdf

PASSWORD = "hunter2hunter2"


async def _user(kit, username) -> User:
    async with kit.sessionmaker() as s:
        user = User(username=username, password_hash=hash_password(PASSWORD))
        s.add(user)
        await s.commit()
        return user


async def _as(kit, username):
    r = await kit.client.post(
        "/api/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert r.status_code == 200


async def _part(kit, pages=8) -> str:
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=pages), "application/pdf")},
        data={"metadata": json.dumps({"title": "Hymn"})},
    )
    assert r.status_code == 201, r.text
    return r.json()["part"]["id"]


async def test_set_read_and_clear_a_flow(app_kit):
    await _user(app_kit, "member")
    await _as(app_kit, "member")
    part = await _part(app_kit)
    url = f"/api/v1/parts/{part}/flow"
    assert (await app_kit.client.get(url)).json() == {
        "segments": [],
        "enabled": True,
        "updated_at": None,
    }

    r = await app_kit.client.put(url, json={"segments": [[1, 4], [1, 2], [5, 8]]})
    assert r.status_code == 200, r.text
    assert r.json()["segments"] == [[1, 4], [1, 2], [5, 8]]
    assert (await app_kit.client.get(url)).json()["segments"] == [[1, 4], [1, 2], [5, 8]]

    # Saving again replaces it.
    await app_kit.client.put(url, json={"segments": [[1, 3], [2, 3], [4, 8]]})
    assert (await app_kit.client.get(url)).json()["segments"] == [[1, 3], [2, 3], [4, 8]]

    assert (await app_kit.client.delete(url)).status_code == 204
    assert (await app_kit.client.get(url)).json()["segments"] == []
    # An empty order clears it too.
    await app_kit.client.put(url, json={"segments": [[2, 8]]})
    assert (await app_kit.client.put(url, json={"segments": []})).json() == {
        "segments": [],
        "enabled": True,
        "updated_at": None,
    }


async def test_a_flow_is_yours_alone(app_kit):
    await _user(app_kit, "alex")
    await _user(app_kit, "sam")
    await _as(app_kit, "alex")
    part = await _part(app_kit)
    await app_kit.client.put(f"/api/v1/parts/{part}/flow", json={"segments": [[1, 2], [5, 8]]})
    await _as(app_kit, "sam")
    assert (await app_kit.client.get(f"/api/v1/parts/{part}/flow")).json()["segments"] == []
    await app_kit.client.put(f"/api/v1/parts/{part}/flow", json={"segments": [[8, 8]]})
    await _as(app_kit, "alex")
    assert (await app_kit.client.get(f"/api/v1/parts/{part}/flow")).json()["segments"] == [
        [1, 2],
        [5, 8],
    ]


async def test_bad_orders_are_refused(app_kit):
    await _user(app_kit, "member")
    await _as(app_kit, "member")
    part = await _part(app_kit, pages=4)
    url = f"/api/v1/parts/{part}/flow"
    for bad in (
        [[0, 2]],
        [[1, 5]],
        [[3, 2]],
        [[1]],
        [[1, 2, 3]],
        "1-4",
        [["1", "2"]],
        [[1, 1]] * 201,
    ):
        r = await app_kit.client.put(url, json={"segments": bad})
        assert r.status_code == 422, (bad, r.text)
    assert (
        await app_kit.client.put(
            "/api/v1/parts/00000000-0000-0000-0000-000000000001/flow", json={"segments": []}
        )
    ).status_code == 404


async def test_needs_login(app_kit):
    assert (
        await app_kit.client.get("/api/v1/parts/00000000-0000-0000-0000-000000000001/flow")
    ).status_code == 401


async def test_switch_a_flow_off_and_on_keeping_it(app_kit):
    """openclef#88: off plays page order but keeps the flow; saving a new
    order keeps it off; a part with no flow has nothing to switch."""
    await _user(app_kit, "member")
    await _as(app_kit, "member")
    part = await _part(app_kit)
    url = f"/api/v1/parts/{part}/flow"
    r = await app_kit.client.patch(url, json={"enabled": False})
    assert (r.status_code, r.json()["detail"]) == (404, "flow_not_found")

    await app_kit.client.put(url, json={"segments": [[1, 4], [1, 2], [5, 8]]})
    r = await app_kit.client.patch(url, json={"enabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False and r.json()["segments"] == [[1, 4], [1, 2], [5, 8]]
    assert (await app_kit.client.get(url)).json()["enabled"] is False

    # A new order keeps it off.
    r = await app_kit.client.put(url, json={"segments": [[1, 3], [2, 8]]})
    assert r.json()["enabled"] is False

    r = await app_kit.client.patch(url, json={"enabled": True})
    assert r.json()["enabled"] is True
    assert (await app_kit.client.get(url)).json() == {**r.json()}
    assert (await app_kit.client.patch(url, json={"enabled": "maybe"})).status_code == 422


async def test_switching_is_yours_alone(app_kit):
    await _user(app_kit, "alex")
    await _user(app_kit, "sam")
    await _as(app_kit, "alex")
    part = await _part(app_kit)
    url = f"/api/v1/parts/{part}/flow"
    await app_kit.client.put(url, json={"segments": [[1, 2], [1, 8]]})
    await _as(app_kit, "sam")
    await app_kit.client.put(url, json={"segments": [[8, 8], [1, 8]]})
    await app_kit.client.patch(url, json={"enabled": False})
    await _as(app_kit, "alex")
    assert (await app_kit.client.get(url)).json()["enabled"] is True
