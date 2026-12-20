"""Recently deleted parts and setlists: hidden everywhere, listed for who
may restore them, back exactly as they were, purged after the retention
(openclef#45). Pieces: test_recovery."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from openclef.models.enums import SharePermission, UserRole
from openclef.models.library import Part
from openclef.models.notification import Notification
from openclef.models.setlist import Setlist
from openclef.models.sharing import SetlistShare
from openclef.workers.tasks import generate_display_copy
from tests.factories import purge_after_retention
from tests.pdf_fixtures import make_scan_pdf
from tests.routes import api_routes
from tests.sharing import share_setlist
from tests.storage_keys import with_keys
from tests.test_routers_setlists import BASE, _login, _piece, _setlist, _user

LIST = "/api/v1/recently-deleted"
STROKE = {"tool": "pen", "color": "black", "width": 1.5, "points": [10, 20, 15, 25.5, 19, 30]}


async def _logout_login(kit, username):
    await kit.client.post("/api/v1/auth/logout")
    await _login(kit, username)


# --- Every route that takes a part or setlist id -------------------------------

# A valid request for each route, so the only reason to refuse is the target.
# A route added later fails `test_no_route_reaches_...` until it's listed here.
PART_ROUTES = {
    ("GET", "/api/v1/parts/{part_id}/file"): None,
    ("GET", "/api/v1/parts/{part_id}/thumbnail"): None,
    ("GET", "/api/v1/parts/{part_id}/annotations"): None,
    ("PUT", "/api/v1/parts/{part_id}/annotations/{page_number}/{visibility}"): {
        "parent_revision_id": None,
        "strokes": [STROKE],
    },
    ("GET", "/api/v1/parts/{part_id}/export"): None,
    ("GET", "/api/v1/parts/{part_id}/flow"): None,
    ("PUT", "/api/v1/parts/{part_id}/flow"): {"segments": [[1, 2]]},
    ("PATCH", "/api/v1/parts/{part_id}/flow"): {"enabled": False},
    ("DELETE", "/api/v1/parts/{part_id}/flow"): None,
    ("DELETE", "/api/v1/arrangements/{arrangement_id}/parts/{part_id}"): None,
}
SETLIST_ROUTES = {
    ("GET", "/api/v1/setlists/{setlist_id}"): None,
    ("PATCH", "/api/v1/setlists/{setlist_id}"): {"name": "Renamed"},
    ("DELETE", "/api/v1/setlists/{setlist_id}"): None,
    ("PUT", "/api/v1/setlists/{setlist_id}/items"): {"entries": []},
    ("POST", "/api/v1/setlists/{setlist_id}/items"): "piece",
    ("GET", "/api/v1/setlists/{setlist_id}/shares"): None,
    ("POST", "/api/v1/setlists/{setlist_id}/shares"): "share",
    ("GET", "/api/v1/setlists/{setlist_id}/access"): None,
    ("PATCH", "/api/v1/setlists/{setlist_id}/shares/{share_id}"): {"permission": "contribute"},
    ("DELETE", "/api/v1/setlists/{setlist_id}/shares/{share_id}"): None,
}


def _routes(name: str) -> set[tuple[str, str]]:
    return {
        (method, path)
        for method, path in api_routes()
        if "{" + name + "}" in path and not path.startswith(LIST)
    }


def test_every_part_and_setlist_route_is_checked_below():
    assert _routes("part_id") == set(PART_ROUTES)
    assert _routes("setlist_id") == set(SETLIST_ROUTES)


async def test_no_route_reaches_a_deleted_part(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    ).status_code == 204
    for (method, path), body in PART_ROUTES.items():
        url = path.format(arrangement_id=piece, part_id=cello, page_number=1, visibility="private")
        r = await app_kit.client.request(method, url, json=body)
        assert (r.status_code, r.json().get("detail")) == (404, "part_not_found"), (
            method,
            path,
            r.text,
        )
    # The same requests work on the part that's still there, so it's the
    # delete that refuses them (the last one deletes it, so it goes last).
    for (method, path), body in PART_ROUTES.items():
        url = path.format(arrangement_id=piece, part_id=full, page_number=1, visibility="private")
        r = await app_kit.client.request(method, url, json=body)
        # (No worker ran, so there's no thumbnail yet: a different refusal.)
        assert r.status_code < 300 or r.json()["detail"] == "thumbnail_pending", (
            method,
            path,
            r.text,
        )


async def test_no_route_reaches_a_deleted_setlist(app_kit):
    await _user(app_kit, "owner")
    friend = await _user(app_kit, "friend")
    extra = await _user(app_kit, "extra")
    await _login(app_kit, "owner")
    piece, _ = await _piece(app_kit, "Hymn")

    async def prepared(name):
        setlist = await _setlist(app_kit, name)
        await share_setlist(
            app_kit, setlist["id"], user_id=friend.id, permission=SharePermission.CONTRIBUTE
        )
        async with app_kit.sessionmaker() as s:
            share = (
                await s.execute(
                    select(SetlistShare.id).where(
                        SetlistShare.setlist_id == uuid.UUID(setlist["id"])
                    )
                )
            ).scalar_one()
        return setlist["id"], share

    named = {
        "piece": {"arrangement_id": piece},
        "share": {"user_id": str(extra.id), "permission": "view"},
    }

    def bodies(body):
        return named[body] if isinstance(body, str) else body

    gone, gone_share = await prepared("Gone")
    assert (await app_kit.client.delete(f"{BASE}/{gone}")).status_code == 204
    kept, kept_share = await prepared("Kept")
    for who in ("owner", "friend"):
        await _logout_login(app_kit, who)
        for (method, path), body in SETLIST_ROUTES.items():
            url = path.format(setlist_id=gone, share_id=gone_share)
            r = await app_kit.client.request(method, url, json=bodies(body))
            assert (r.status_code, r.json().get("detail")) == (404, "setlist_not_found"), (
                who,
                method,
                path,
                r.text,
            )
        listed = [s["id"] for s in (await app_kit.client.get(BASE)).json()]
        assert listed == [kept]
    # The owner can do all of it to the setlist that's still there (deleting
    # it last).
    await _logout_login(app_kit, "owner")
    for (method, path), body in sorted(
        SETLIST_ROUTES.items(), key=lambda r: r[0] == ("DELETE", "/api/v1/setlists/{setlist_id}")
    ):
        url = path.format(setlist_id=kept, share_id=kept_share)
        r = await app_kit.client.request(method, url, json=bodies(body))
        assert r.status_code < 300, (method, path, r.text)


# --- Parts ----------------------------------------------------------------------


async def test_a_deleted_part_is_listed_and_any_member_brings_it_back_with_its_notes(app_kit):
    await _user(app_kit, "uploader")
    await _user(app_kit, "other")
    await _login(app_kit, "uploader")
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    r = await app_kit.client.put(
        f"/api/v1/parts/{cello}/annotations/1/private",
        json={"parent_revision_id": None, "strokes": [STROKE]},
    )
    assert r.status_code == 200, r.text
    r = await app_kit.client.put(f"/api/v1/parts/{cello}/flow", json={"segments": [[1, 3], [2, 3]]})
    assert r.status_code == 200, r.text
    assert (
        await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    ).status_code == 204

    detail = (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).json()
    assert [p["id"] for p in detail["parts"]] == [full]
    library = (await app_kit.client.get("/api/v1/arrangements")).json()["items"][0]
    assert library["cover_part_id"] == full

    await _logout_login(app_kit, "other")
    listing = (await app_kit.client.get(LIST)).json()
    (deleted,) = listing["parts"]
    assert (
        deleted["id"],
        deleted["label"],
        deleted["arrangement_id"],
        deleted["arrangement_title"],
    ) == (
        cello,
        "Cello",
        piece,
        "Trio",
    )
    assert (deleted["deleted_by_username"], deleted["page_count"], listing["pieces"]) == (
        "uploader",
        3,
        [],
    )
    r = await app_kit.client.post(f"{LIST}/parts/{cello}/restore")
    assert (r.status_code, r.json()["arrangement_id"]) == (200, piece)
    assert (await app_kit.client.get(LIST)).json()["parts"] == []

    detail = (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).json()
    assert [p["id"] for p in detail["parts"]] == [full, cello]
    await _logout_login(app_kit, "uploader")
    flow = (await app_kit.client.get(f"/api/v1/parts/{cello}/flow")).json()
    assert flow["segments"] == [[1, 3], [2, 3]]
    (layer,) = (await app_kit.client.get(f"/api/v1/parts/{cello}/annotations")).json()
    assert layer["strokes"] == [STROKE]


async def test_restoring_a_part_needs_a_deleted_part_on_a_piece_in_the_library(app_kit):
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _login(app_kit, "boss")
    piece, (_, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    for target in (cello, str(uuid.uuid4())):
        r = await app_kit.client.post(f"{LIST}/parts/{target}/restore")
        assert (r.status_code, r.json()["detail"]) == (404, "deleted_part_not_found")
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    # The piece's own entry stands for its parts meanwhile.
    listing = (await app_kit.client.get(LIST)).json()
    assert (len(listing["pieces"]), listing["parts"]) == (1, [])
    assert listing["pieces"][0]["parts"] == 1
    r = await app_kit.client.post(f"{LIST}/parts/{cello}/restore")
    assert (r.status_code, r.json()["detail"]) == (409, "piece_deleted")

    # Restoring the piece doesn't bring back a part deleted on its own.
    assert (await app_kit.client.post(f"{LIST}/pieces/{piece}/restore")).status_code == 200
    detail = (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).json()
    assert [p["label"] for p in detail["parts"]] == ["Full Score"]
    assert [p["id"] for p in (await app_kit.client.get(LIST)).json()["parts"]] == [cello]


async def test_a_setlist_save_keeps_the_choice_of_a_deleted_part(app_kit):
    await _user(app_kit, "owner")
    await _login(app_kit, "owner")
    piece, (_, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    setlist = await _setlist(app_kit)
    url = f"{BASE}/{setlist['id']}/items"
    await app_kit.client.post(url, json={"arrangement_id": piece, "part_id": cello})
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")

    (entry,) = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()["items"]
    # What the page sends back: the entry as it was read.
    r = await app_kit.client.put(
        url, json={"entries": [{"id": entry["id"], "part_id": entry["part_id"]}]}
    )
    assert r.status_code == 200, r.text
    # A deleted part can't be chosen, on a new entry or an old one.
    r = await app_kit.client.post(url, json={"arrangement_id": piece, "part_id": cello})
    assert (r.status_code, r.json()["detail"]) == (422, "part_not_in_arrangement")
    r = await app_kit.client.put(
        url, json={"entries": [{"arrangement_id": piece, "part_id": cello}]}
    )
    assert (r.status_code, r.json()["detail"]) == (422, "part_not_in_arrangement")

    await app_kit.client.post(f"{LIST}/parts/{cello}/restore")
    (entry,) = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()["items"]
    assert (entry["part_id"], entry["effective_part_id"]) == (cello, cello)


async def test_a_part_is_purged_after_the_retention_with_files_made_after_its_delete(app_kit):
    """The viewing copy may be finished after the delete, so the purge reads
    the keys from the row then."""
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    piece, _ = await _piece(app_kit, "Trio")
    r = await app_kit.client.post(
        f"/api/v1/arrangements/{piece}/parts",
        files={"file": ("scan.pdf", make_scan_pdf(1200), "application/pdf")},
    )
    scan = await with_keys(app_kit, r.json())
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{scan['id']}")
    await generate_display_copy(uuid.UUID(scan["id"]))
    copy = f"display/{scan['id']}.pdf"
    assert await app_kit.storage.exists(copy)

    assert (await purge_after_retention(app_kit, days=29)).parts == 0
    result = await purge_after_retention(app_kit)
    assert (result.parts, result.failed) == (1, 0)
    assert not await app_kit.storage.exists(copy)
    assert not await app_kit.storage.exists(scan["storage_key"])
    assert (await app_kit.client.get(LIST)).json()["parts"] == []
    r = await app_kit.client.post(f"{LIST}/parts/{scan['id']}/restore")
    assert r.status_code == 404


async def test_a_restored_part_is_not_purged(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    piece, (_, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    await app_kit.client.post(f"{LIST}/parts/{cello}/restore")
    assert (await purge_after_retention(app_kit)).parts == 0
    assert (await app_kit.client.get(f"/api/v1/parts/{cello}/file")).status_code == 200


# --- Setlists -------------------------------------------------------------------


async def test_a_deleted_setlist_comes_back_for_its_owner_with_entries_and_shares(app_kit):
    await _user(app_kit, "owner")
    friend = await _user(app_kit, "friend")
    await _login(app_kit, "owner")
    piece, _ = await _piece(app_kit, "Hymn")
    other, _ = await _piece(app_kit, "Anthem")
    setlist = await _setlist(app_kit, "Sunday")
    url = f"{BASE}/{setlist['id']}/items"
    for arrangement in (piece, other):
        await app_kit.client.post(url, json={"arrangement_id": arrangement})
    await share_setlist(app_kit, setlist["id"], user_id=friend.id)
    before = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()
    assert (await app_kit.client.delete(f"{BASE}/{setlist['id']}")).status_code == 204
    async with app_kit.sessionmaker() as s:
        deleted_version = (await s.get(Setlist, uuid.UUID(setlist["id"]))).updated_at

    detail = (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).json()
    assert detail["setlists"] == []
    (deleted,) = (await app_kit.client.get(LIST)).json()["setlists"]
    assert (deleted["id"], deleted["name"], deleted["item_count"]) == (setlist["id"], "Sunday", 2)

    # Not for the people it was shared with: they couldn't delete it either.
    await _logout_login(app_kit, "friend")
    assert (await app_kit.client.get(LIST)).json()["setlists"] == []
    r = await app_kit.client.post(f"{LIST}/setlists/{setlist['id']}/restore")
    assert (r.status_code, r.json()["detail"]) == (404, "deleted_setlist_not_found")

    await _logout_login(app_kit, "owner")
    assert (
        await app_kit.client.post(f"{LIST}/setlists/{setlist['id']}/restore")
    ).status_code == 200
    after = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()
    assert [(e["id"], e["title"]) for e in after["items"]] == [
        (e["id"], e["title"]) for e in before["items"]
    ]
    assert after["shared"] is True
    # A tab holding the old copy must reload before saving.
    assert after["updated_at"] not in (before["updated_at"], deleted_version.isoformat())
    assert after["updated_at"] > deleted_version.isoformat()
    await _logout_login(app_kit, "friend")
    assert (await app_kit.client.get(f"{BASE}/{setlist['id']}")).status_code == 200
    # Restoring twice: nothing deleted to restore.
    await _logout_login(app_kit, "owner")
    r = await app_kit.client.post(f"{LIST}/setlists/{setlist['id']}/restore")
    assert r.status_code == 404


async def test_a_setlist_is_purged_after_the_retention_unless_restored(app_kit):
    await _user(app_kit, "owner")
    await _login(app_kit, "owner")
    gone = await _setlist(app_kit, "Gone")
    back = await _setlist(app_kit, "Back")
    for setlist in (gone, back):
        await app_kit.client.delete(f"{BASE}/{setlist['id']}")
    await app_kit.client.post(f"{LIST}/setlists/{back['id']}/restore")
    assert (await purge_after_retention(app_kit, days=29)).setlists == 0
    assert (await purge_after_retention(app_kit)).setlists == 1
    async with app_kit.sessionmaker() as s:
        assert [s.name for s in (await s.execute(select(Setlist))).scalars()] == ["Back"]
    assert (await app_kit.client.get(LIST)).json()["setlists"] == []


async def test_a_deleted_setlist_is_not_handed_on_with_an_account(app_kit):
    leaver = await _user(app_kit, "leaver")
    friend = await _user(app_kit, "friend")
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _login(app_kit, "leaver")
    setlist = await _setlist(app_kit, "Shared but deleted")
    await share_setlist(app_kit, setlist["id"], user_id=friend.id)
    await app_kit.client.delete(f"{BASE}/{setlist['id']}")
    await _logout_login(app_kit, "boss")
    plan = (await app_kit.client.get(f"/api/v1/users/{leaver.id}/deletion-plan")).json()
    assert plan["setlists"] == []
    assert (
        await app_kit.client.request("DELETE", f"/api/v1/users/{leaver.id}", json={})
    ).status_code == 204
    async with app_kit.sessionmaker() as s:
        assert (await s.execute(select(Setlist))).first() is None


# --- Notices ----------------------------------------------------------------------


async def test_restoring_a_piece_tells_the_owners_of_setlists_it_is_back_on(app_kit):
    """They were told when it went. Not the restorer, and not the owner of a
    setlist that is itself deleted."""
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    singer = await _user(app_kit, "singer")
    gone_owner = await _user(app_kit, "gone_owner")
    await _login(app_kit, "boss")
    piece, _ = await _piece(app_kit, "Hymn")
    for who, name in (("singer", "Sunday"), ("gone_owner", "Old"), ("boss", "Mine")):
        await _logout_login(app_kit, who)
        setlist = await _setlist(app_kit, name)
        await app_kit.client.post(f"{BASE}/{setlist['id']}/items", json={"arrangement_id": piece})
        if who == "gone_owner":
            await app_kit.client.delete(f"{BASE}/{setlist['id']}")
    await _logout_login(app_kit, "boss")
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    await _logout_login(app_kit, "singer")
    r = await app_kit.client.post(f"{LIST}/pieces/{piece}/restore")
    assert r.json()["setlist_entries"] == 3

    async with app_kit.sessionmaker() as s:
        rows = (
            await s.execute(
                select(Notification.user_id, Notification.kind, Notification.setlist_name)
            )
        ).all()
    by_kind = {}
    for user_id, kind, name in rows:
        by_kind.setdefault(kind, set()).add((user_id, name))
    # Deleting told the singer (the deleted setlist's owner wasn't told).
    assert by_kind["setlist_piece_deleted"] == {(singer.id, "Sunday")}
    # The singer restored it, so only the admin hears (about their own).
    restored = by_kind["setlist_piece_restored"]
    assert {name for _, name in restored} == {"Mine"}
    assert gone_owner.id not in {uid for uid, _ in restored}


@pytest.mark.parametrize("make", ["part", "setlist"])
async def test_deleting_twice_is_not_found(app_kit, make):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    if make == "part":
        piece, (_, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
        url = f"/api/v1/arrangements/{piece}/parts/{cello}"
    else:
        url = f"{BASE}/{(await _setlist(app_kit))['id']}"
    assert (await app_kit.client.delete(url)).status_code == 204
    assert (await app_kit.client.delete(url)).status_code == 404


async def test_the_part_count_in_operations_leaves_out_deleted_parts(app_kit):
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _login(app_kit, "boss")
    piece, (_, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{cello}")
    totals = (await app_kit.client.get("/api/v1/admin/operations")).json()["totals"]
    assert totals["parts"] == 1
    async with app_kit.sessionmaker() as s:
        assert (await s.get(Part, uuid.UUID(cello))).deleted_at is not None


async def test_the_library_cover_skips_a_deleted_first_part(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    piece, (full, cello) = await _piece(app_kit, "Trio", extra_part="Cello")
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}/parts/{full}")
    library = (await app_kit.client.get("/api/v1/arrangements")).json()["items"][0]
    assert library["cover_part_id"] == cello


async def test_a_deleted_setlist_is_not_counted_on_the_piece_page(app_kit):
    """The admin's delete question counts setlists they can't see; a
    deleted one would make it say the piece is on more setlists than it is."""
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _user(app_kit, "singer")
    await _login(app_kit, "boss")
    piece, _ = await _piece(app_kit, "Hymn")
    await _logout_login(app_kit, "singer")
    for name in ("Kept", "Gone"):
        setlist = await _setlist(app_kit, name)
        await app_kit.client.post(f"{BASE}/{setlist['id']}/items", json={"arrangement_id": piece})
    await app_kit.client.delete(f"{BASE}/{setlist['id']}")
    await _logout_login(app_kit, "boss")
    detail = (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).json()
    assert detail["hidden_setlist_count"] == 1
