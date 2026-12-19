"""Recently deleted pieces: hidden, listed for every member, restorable
until the purge (openclef#45). Parts and setlists: test_recently_deleted."""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine

from openclef.models.enums import UserRole
from openclef.models.setlist import SetlistItem
from tests.factories import purge_after_retention
from tests.test_routers_setlists import BASE, _login, _piece, _setlist, _user

LIST = "/api/v1/recently-deleted"
RESTORE = "/api/v1/recently-deleted/pieces"


async def _admin_with_setlist(kit):
    """An admin, a piece with two parts on a setlist (second part picked),
    and another piece. Returns (piece id, part ids, setlist)."""
    await _user(kit, "boss", role=UserRole.ADMIN)
    await _login(kit, "boss")
    piece, parts = await _piece(kit, "Elegy", extra_part="Cello")
    other, _ = await _piece(kit, "Other")
    setlist = await _setlist(kit, "Recital")
    url = f"{BASE}/{setlist['id']}/items"
    assert (
        await kit.client.post(url, json={"arrangement_id": piece, "part_id": parts[1]})
    ).status_code == 201
    assert (await kit.client.post(url, json={"arrangement_id": other})).status_code == 201
    return piece, parts, setlist


async def test_restore_brings_back_the_piece_and_its_setlist_entry(app_kit):
    piece, parts, setlist = await _admin_with_setlist(app_kit)
    before = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{piece}")).status_code == 204

    listing = (await app_kit.client.get(LIST)).json()
    assert listing["retention_days"] == 30
    (deleted,) = listing["pieces"]
    assert (deleted["id"], deleted["title"], deleted["parts"], deleted["setlist_entries"]) == (
        piece,
        "Elegy",
        2,
        1,
    )
    assert deleted["deleted_by_username"] == "boss"
    # Adding a deleted piece to a setlist fails like adding a missing one.
    r = await app_kit.client.post(f"{BASE}/{setlist['id']}/items", json={"arrangement_id": piece})
    assert r.status_code in (404, 409, 422), r.text

    r = await app_kit.client.post(f"{RESTORE}/{piece}/restore")
    assert r.status_code == 200, r.text
    assert r.json() == {"id": piece, "setlist_entries": 1, "arrangement_id": None}
    assert (await app_kit.client.get(LIST)).json()["pieces"] == []
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 200
    assert (await app_kit.client.get(f"/api/v1/parts/{parts[1]}/file")).status_code == 200

    after = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()
    entry = after["items"][0]
    assert (entry["arrangement_id"], entry["part_id"], entry["removed"], entry["available"]) == (
        piece,
        parts[1],
        None,
        True,
    )
    assert entry["id"] == before["items"][0]["id"]
    # The setlist changed, so a tab holding the old copy must reload.
    assert after["updated_at"] != before["updated_at"]
    async with app_kit.sessionmaker() as s:
        row = (
            await s.execute(select(SetlistItem).where(SetlistItem.id == uuid.UUID(entry["id"])))
        ).scalar_one()
        assert (
            row.deleted_at,
            row.title_snapshot,
            row.removed_arrangement_id,
            row.removed_part_id,
        ) == (
            None,
            None,
            None,
            None,
        )


async def test_an_entry_survives_a_save_while_its_piece_is_deleted(app_kit):
    """A save rewrites every entry; the remembered piece must survive it."""
    piece, _, setlist = await _admin_with_setlist(app_kit)
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    url = f"{BASE}/{setlist['id']}/items"
    gone, kept = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()["items"]
    added, _ = await _piece(app_kit, "Added")
    # The deleted entry first, so the bulk insert reads its columns first.
    entries = [{"id": gone["id"]}, {"id": kept["id"]}, {"arrangement_id": added}]
    r = await app_kit.client.put(url, json={"entries": entries})
    assert r.status_code == 200, r.text
    assert (await app_kit.client.post(f"{RESTORE}/{piece}/restore")).json()["setlist_entries"] == 1
    items = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()["items"]
    assert [item["title"] for item in items] == ["Elegy", "Other", "Added"]
    assert items[0]["arrangement_id"] == piece


async def test_an_entry_whose_part_went_comes_back_on_the_first_part(app_kit):
    piece, parts, setlist = await _admin_with_setlist(app_kit)
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    # The part can only go while the piece is visible, so remove it in the
    # database the way a purge of that part would.
    async with app_kit.sessionmaker() as s:
        await s.execute(text("DELETE FROM parts WHERE id = :id"), {"id": uuid.UUID(parts[1])})
        await s.commit()
    assert (await app_kit.client.post(f"{RESTORE}/{piece}/restore")).status_code == 200
    entry = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()["items"][0]
    assert (entry["arrangement_id"], entry["part_id"]) == (piece, None)


async def test_any_member_sees_and_restores_a_deleted_piece(app_kit):
    """The library is shared, so its recently deleted pieces are too. Only
    the delete itself stays with admins."""
    piece, _, _ = await _admin_with_setlist(app_kit)
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 404
    names = [p["title"] for p in (await app_kit.client.get("/api/v1/arrangements")).json()["items"]]
    assert names == ["Other"]
    assert [p["id"] for p in (await app_kit.client.get(LIST)).json()["pieces"]] == [piece]
    other = (await app_kit.client.get("/api/v1/arrangements")).json()["items"][0]["id"]
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{other}")).status_code == 403
    assert (await app_kit.client.post(f"{RESTORE}/{piece}/restore")).status_code == 200
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 200


async def test_restore_needs_a_deleted_piece(app_kit):
    piece, _, _ = await _admin_with_setlist(app_kit)
    for target in (piece, str(uuid.uuid4())):
        r = await app_kit.client.post(f"{RESTORE}/{target}/restore")
        assert (r.status_code, r.json()["detail"]) == (404, "deleted_piece_not_found")


async def test_after_the_purge_the_entry_stays_deleted_for_good(app_kit):
    piece, parts, setlist = await _admin_with_setlist(app_kit)
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    result = await purge_after_retention(app_kit)
    assert (result.pieces, result.failed) == (1, 0)
    assert (await app_kit.client.get(LIST)).json()["pieces"] == []
    assert (await app_kit.client.post(f"{RESTORE}/{piece}/restore")).status_code == 404
    gone = (await app_kit.client.get(f"{BASE}/{setlist['id']}")).json()["items"][0]
    assert (gone["removed"], gone["title"]) == ("deleted", "Elegy")
    async with app_kit.sessionmaker() as s:
        row = (
            await s.execute(select(SetlistItem).where(SetlistItem.id == uuid.UUID(gone["id"])))
        ).scalar_one()
        assert row.removed_arrangement_id is None and row.removed_part_id is None


async def test_a_restored_piece_is_not_purged(app_kit):
    piece, _, _ = await _admin_with_setlist(app_kit)
    await app_kit.client.delete(f"/api/v1/arrangements/{piece}")
    await app_kit.client.post(f"{RESTORE}/{piece}/restore")
    assert (await purge_after_retention(app_kit)).pieces == 0
    assert (await app_kit.client.get(f"/api/v1/arrangements/{piece}")).status_code == 200


async def test_housekeeping_skips_while_another_pass_holds_the_lock(app_kit, database_url):
    from openclef.workers.housekeeping import LOCK_KEY, run_once

    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": LOCK_KEY})
            assert await asyncio.wait_for(run_once(), 30) is False
            await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
        assert await asyncio.wait_for(run_once(), 30) is True
    finally:
        await engine.dispose()


# --- One failure doesn't stop the rest (openclef#100) -------------------


async def test_a_piece_that_fails_to_purge_leaves_the_others_to_go(app_kit, monkeypatch):
    from openclef.services import recovery

    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _login(app_kit, "boss")
    stuck, _ = await _piece(app_kit, "Stuck")
    fine, _ = await _piece(app_kit, "Fine")
    # Deleted first, so it comes first on every run: it used to stop them all.
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{stuck}")).status_code == 204
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{fine}")).status_code == 204

    real_keys = recovery._piece_keys

    async def keys(db, arrangement_id):
        if str(arrangement_id) == stuck:
            raise RuntimeError("simulated failure")
        return await real_keys(db, arrangement_id)

    monkeypatch.setattr(recovery, "_piece_keys", keys)
    result = await purge_after_retention(app_kit)
    assert (result.pieces, result.skipped) == (1, 1)
    left = [p["id"] for p in (await app_kit.client.get(LIST)).json()["pieces"]]
    assert left == [stuck]

    monkeypatch.setattr(recovery, "_piece_keys", real_keys)
    assert (await purge_after_retention(app_kit)).pieces == 1  # the next run takes it


async def test_a_failing_purge_still_lets_the_backup_run(app_kit, monkeypatch):
    from openclef.workers import housekeeping

    async def broken(*args, **kwargs):
        raise RuntimeError("simulated failure")

    backups = []

    async def backup_step(session, storage, *, requested):
        backups.append(requested)

    monkeypatch.setattr(housekeeping, "purge_deleted", broken)
    monkeypatch.setattr(housekeeping, "backup_step", backup_step)
    assert await asyncio.wait_for(housekeeping.run_once(requested_backup=True), 30) is True
    assert backups == [True]
