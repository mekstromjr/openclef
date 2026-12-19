"""Deleting an account: what's kept, for whom, and what goes (openclef#65,
simplified by openclef#85). Pieces belong to the shared library, so they
always stay; only setlists and groups are handed on or deleted."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from openclef.models.enums import UserRole
from openclef.models.library import Arrangement, ArrangementTag, Part, Tag
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.sharing import Group, SetlistShare
from openclef.models.user import User
from openclef.services.uploads import thumbnail_key
from tests.pdf_fixtures import make_pdf
from tests.test_access import _login, _upload, _user
from tests.test_groups import _add, _group
from tests.test_setlist_shares import _setlist
from tests.test_setlist_shares import _share as _share_setlist

pytestmark = pytest.mark.asyncio

USERS = "/api/v1/users"


async def _plan(kit, user) -> dict:
    r = await kit.client.get(f"{USERS}/{user.id}/deletion-plan")
    assert r.status_code == 200, r.text
    return r.json()


async def _delete(kit, user, **owners):
    body = {kind: {str(k): str(v) for k, v in picks.items()} for kind, picks in owners.items()}
    return await kit.client.request("DELETE", f"{USERS}/{user.id}", json=body or None)


async def _owner_of(kit, model, item_id) -> uuid.UUID | None:
    async with kit.sessionmaker() as s:
        row = (
            await s.execute(select(model.owner_id).where(model.id == uuid.UUID(str(item_id))))
        ).first()
        return row[0] if row else None


async def _piece(kit, piece) -> Arrangement | None:
    async with kit.sessionmaker() as s:
        return await s.get(Arrangement, uuid.UUID(str(piece)))


async def _admin(kit):
    admin = await _user(kit, "admin", role=UserRole.ADMIN)
    await _login(kit, "admin")
    return admin


async def test_pieces_stay_and_unshared_things_go(app_kit):
    """Alice's piece stays in the library with no "added by"; her setlist and
    group that nobody else holds go with her."""
    alice = await _user(app_kit, "alice")
    await _login(app_kit, "alice")
    piece, part = await _upload(app_kit, "Diary")
    setlist = await _setlist(app_kit, "Practice", piece)
    await _group(app_kit, "Just me")  # nobody else is in it
    async with app_kit.sessionmaker() as s:
        key = (await s.execute(select(Part.storage_key))).scalar_one()
    thumb = thumbnail_key(part)

    async def png():
        yield b"png"

    await app_kit.storage.put(thumb, png())

    admin = await _admin(app_kit)
    plan = await _plan(app_kit, alice)
    assert plan == {
        "user": {"id": str(alice.id), "username": "alice"},
        "setlists": [],
        "groups": [],
        "deleted": {"arrangements": 0, "setlists": 1, "groups": 1},
        "pieces_kept": 1,
    }

    r = await _delete(app_kit, alice)
    assert r.status_code == 204, r.text
    kept = await _piece(app_kit, piece)
    assert kept is not None and kept.added_by is None
    assert await _owner_of(app_kit, Setlist, setlist) is None
    # The piece's files stay with it.
    assert await app_kit.storage.exists(key)
    assert await app_kit.storage.exists(thumb)
    async with app_kit.sessionmaker() as s:
        assert (await s.execute(select(Part.uploaded_by))).scalar_one() is None
        names = set((await s.execute(select(User.username))).scalars())
        assert names == {"admin"}  # no placeholder account
        assert (await s.execute(select(Group))).first() is None

    # Everyone still lists it, with nobody named as adding it.
    [listed] = (await app_kit.client.get("/api/v1/arrangements")).json()["items"]
    assert (listed["id"], listed["added_by"], listed["added_by_username"]) == (piece, None, None)
    assert admin.id


async def test_a_piece_still_opens_after_its_adder_is_deleted(app_kit):
    alice = await _user(app_kit, "alice")
    await _login(app_kit, "alice")
    piece, _ = await _upload(app_kit, "Diary")
    await _admin(app_kit)
    assert (await _delete(app_kit, alice)).status_code == 204
    r = await app_kit.client.get(f"/api/v1/arrangements/{piece}")
    assert r.status_code == 200, r.text
    detail = r.json()
    assert (detail["title"], detail["added_by"], detail["added_by_username"]) == (
        "Diary",
        None,
        None,
    )
    assert [part["uploaded_by"] for part in detail["parts"]] == [None]


async def test_a_shared_setlist_moves_to_its_holder_and_an_unshared_one_goes(app_kit):
    alice = await _user(app_kit, "alice")
    bob = await _user(app_kit, "bob")
    await _login(app_kit, "alice")
    piece, _ = await _upload(app_kit, "Anthem")
    shared = await _setlist(app_kit, "Recital", piece)
    await _share_setlist(app_kit, shared, user=bob)
    private = await _setlist(app_kit, "Practice", piece)

    await _admin(app_kit)
    plan = await _plan(app_kit, alice)
    assert plan["setlists"] == [
        {"id": shared, "name": "Recital", "suggested_owner": {"id": str(bob.id), "username": "bob"}}
    ]
    assert plan["deleted"] == {"arrangements": 0, "setlists": 1, "groups": 0}
    assert plan["pieces_kept"] == 1

    assert (await _delete(app_kit, alice)).status_code == 204
    assert await _owner_of(app_kit, Setlist, shared) == bob.id
    assert await _owner_of(app_kit, Setlist, private) is None
    async with app_kit.sessionmaker() as s:
        # An owner isn't also shared with.
        assert (await s.execute(select(SetlistShare))).first() is None
    await _login(app_kit, "bob")
    r = await app_kit.client.get(f"/api/v1/setlists/{shared}")
    assert [(e["title"], e["available"]) for e in r.json()["items"]] == [("Anthem", True)]
    assert r.json()["can_manage"] is True


async def test_a_setlist_held_through_a_group_goes_to_the_pick(app_kit):
    """Holders through a group count; the first by name is suggested, and
    the admin may pick another holder."""
    alice = await _user(app_kit, "alice")
    bob = await _user(app_kit, "bob")
    carol = await _user(app_kit, "carol")
    await _login(app_kit, "alice")
    setlist = await _setlist(app_kit, "Concert")
    choir = await _group(app_kit)
    await _add(app_kit, choir, carol)
    await _add(app_kit, choir, bob)
    assert (await _share_setlist(app_kit, setlist, group=choir)).status_code == 201

    await _admin(app_kit)
    [kept] = (await _plan(app_kit, alice))["setlists"]
    assert kept["suggested_owner"]["username"] == "bob"
    assert (await _delete(app_kit, alice, setlists={setlist: carol.id})).status_code == 204
    assert await _owner_of(app_kit, Setlist, setlist) == carol.id
    await _login(app_kit, "bob")
    assert (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).status_code == 200


async def test_groups_move_to_a_member(app_kit):
    alice = await _user(app_kit, "alice")
    bob = await _user(app_kit, "bob")
    carol = await _user(app_kit, "carol")
    dave = await _user(app_kit, "dave")
    await _login(app_kit, "alice")
    choir = await _group(app_kit)
    await _add(app_kit, choir, bob)
    await _add(app_kit, choir, carol)

    await _admin(app_kit)
    plan = await _plan(app_kit, alice)
    [group] = plan["groups"]
    assert [m["username"] for m in group["members"]] == ["bob", "carol"]
    assert group["suggested_owner"]["username"] == "bob"

    r = await _delete(app_kit, alice, groups={choir["id"]: dave.id})
    assert (r.status_code, r.json()["detail"]) == (422, "not_a_member")
    r = await _delete(app_kit, alice, groups={choir["id"]: carol.id})
    assert r.status_code == 204, r.text
    assert await _owner_of(app_kit, Group, choir["id"]) == carol.id


async def test_shared_after_the_plan_is_kept(app_kit):
    """The delete decides again: a setlist the dialog called unshared but
    that was shared since is kept, with its suggested owner."""
    alice = await _user(app_kit, "alice")
    bob = await _user(app_kit, "bob")
    await _login(app_kit, "alice")
    setlist = await _setlist(app_kit, "Recital")
    await _admin(app_kit)
    assert (await _plan(app_kit, alice))["deleted"]["setlists"] == 1

    await _login(app_kit, "alice")
    await _share_setlist(app_kit, setlist, user=bob)
    await _login(app_kit, "admin")
    assert (await _delete(app_kit, alice)).status_code == 204
    assert await _owner_of(app_kit, Setlist, setlist) == bob.id


async def test_arrangements_in_the_body_are_ignored(app_kit):
    """Dialogs from before openclef#85 still send piece owners: accepted,
    and the piece stays with no "added by" all the same."""
    alice = await _user(app_kit, "alice")
    await _login(app_kit, "alice")
    piece, _ = await _upload(app_kit, "Diary")
    admin = await _admin(app_kit)
    r = await _delete(app_kit, alice, arrangements={piece: admin.id, uuid.uuid4(): uuid.uuid4()})
    assert r.status_code == 204, r.text
    kept = await _piece(app_kit, piece)
    assert kept is not None and kept.added_by is None


async def test_entries_on_others_setlists_stay(app_kit):
    """Alice added her piece to Carol's setlist: it stays there, playable."""
    alice = await _user(app_kit, "alice")
    await _user(app_kit, "carol")
    await _login(app_kit, "carol")
    setlist = await _setlist(app_kit, "Concert")
    await _share_setlist(app_kit, setlist, user=alice, permission="contribute")
    await _login(app_kit, "alice")
    piece, _ = await _upload(app_kit, "Anthem")
    r = await app_kit.client.post(
        f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": piece}
    )
    assert r.status_code == 201, r.text

    await _admin(app_kit)
    assert (await _delete(app_kit, alice)).status_code == 204
    await _login(app_kit, "carol")
    [entry] = (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).json()["items"]
    assert (entry["title"], entry["available"], entry["removed"]) == ("Anthem", True, None)
    async with app_kit.sessionmaker() as s:
        assert (await s.execute(select(SetlistItem.added_by))).scalar_one() is None


async def test_an_add_in_flight_lands_before_the_delete(app_kit):
    """An add to Carol's setlist is in flight when the delete starts. The
    delete waits for it, then goes through; the entry stays."""
    alice = await _user(app_kit, "alice")
    await _user(app_kit, "carol")
    await _login(app_kit, "carol")
    setlist = await _setlist(app_kit, "Concert")
    await _share_setlist(app_kit, setlist, user=alice, permission="contribute")
    await _login(app_kit, "alice")
    piece, _ = await _upload(app_kit, "Anthem")
    await _admin(app_kit)

    async with app_kit.sessionmaker() as adding:
        adding.add(
            SetlistItem(
                setlist_id=uuid.UUID(setlist),
                position=0,
                arrangement_id=uuid.UUID(piece),
                added_by=alice.id,
            )
        )
        await adding.flush()  # key-share lock on Alice's row
        deleting = asyncio.create_task(_delete(app_kit, alice))
        await asyncio.sleep(0.5)
        assert not deleting.done()
        await adding.commit()
    assert (await deleting).status_code == 204
    async with app_kit.sessionmaker() as s:
        entry = (await s.execute(select(SetlistItem))).scalar_one()
    assert (entry.arrangement_id, entry.added_by) == (uuid.UUID(piece), None)


async def test_parts_and_tags_on_others_pieces_stay(app_kit):
    """Alice added a part and a tag to Bob's piece. They stay, with no adder.
    (The tag's key on its adder used to make the delete fail.)"""
    alice = await _user(app_kit, "alice")
    bob = await _user(app_kit, "bob")
    await _login(app_kit, "bob")
    piece, _ = await _upload(app_kit, "Bob's Anthem")
    await _login(app_kit, "alice")
    r = await app_kit.client.post(
        f"/api/v1/arrangements/{piece}/parts",
        files={"file": ("part.pdf", make_pdf(pages=1), "application/pdf")},
        data={"instrument": "Cello"},
    )
    assert r.status_code == 201, r.text
    r = await app_kit.client.patch(f"/api/v1/arrangements/{piece}", json={"tags": ["hymn"]})
    assert r.status_code == 200, r.text

    await _admin(app_kit)
    assert (await _delete(app_kit, alice)).status_code == 204
    async with app_kit.sessionmaker() as s:
        assert set((await s.execute(select(Part.uploaded_by))).scalars()) == {bob.id, None}
        assert (await s.execute(select(ArrangementTag.added_by))).scalar_one() is None
        assert (await s.execute(select(Tag.name))).scalar_one() == "hymn"
    assert (await _piece(app_kit, piece)).added_by == bob.id


async def test_refusals(app_kit, monkeypatch):
    alice = await _user(app_kit, "alice")
    bob = await _user(app_kit, "bob")
    root = await _user(app_kit, "root", role=UserRole.ADMIN)
    tombstone = await _user(app_kit, "__deleted__")
    await _login(app_kit, "bob")
    bobs = await _setlist(app_kit, "Bob's list")
    r = await app_kit.client.get(f"{USERS}/{alice.id}/deletion-plan")
    assert r.status_code == 403
    assert (await _delete(app_kit, alice)).status_code == 403

    admin = await _admin(app_kit)
    for path in [f"{USERS}/{admin.id}/deletion-plan", f"{USERS}/{admin.id}"]:
        r = await app_kit.client.request("GET" if "plan" in path else "DELETE", path)
        assert (r.status_code, r.json()["detail"]) == (409, "cannot_delete_self")
    assert (await _delete(app_kit, tombstone)).status_code == 404
    monkeypatch.setenv("OPENCLEF_ADMIN_USER", "root")
    r = await _delete(app_kit, root)
    assert (r.status_code, r.json()["detail"]) == (409, "cannot_delete_break_glass")

    # Owners must be for the account's items, going to real other accounts.
    r = await _delete(app_kit, alice, setlists={bobs: admin.id})
    assert (r.status_code, r.json()["detail"]) == (422, "item_not_found")
    await _login(app_kit, "alice")
    setlist = await _setlist(app_kit, "Recital")
    await _login(app_kit, "admin")
    for new_owner in (alice.id, tombstone.id, uuid.uuid4()):
        r = await _delete(app_kit, alice, setlists={setlist: new_owner})
        assert (r.status_code, r.json()["detail"]) == (422, "user_not_found")
    r = await _delete(app_kit, alice, groups={uuid.uuid4(): bob.id})
    assert (r.status_code, r.json()["detail"]) == (422, "group_not_found")
    # Nothing happened.
    assert await _owner_of(app_kit, Setlist, setlist) == alice.id


async def test_deleted_entries_survive_their_adder_and_deleter_going(app_kit):
    """A piece deleted from Carol's setlist, then the accounts of whoever
    added it and whoever deleted it: her entry keeps saying deleted, with
    its title, and nobody named."""
    alice = await _user(app_kit, "alice")
    await _user(app_kit, "carol")
    remover = await _user(app_kit, "remover", role=UserRole.ADMIN)
    await _login(app_kit, "alice")
    piece, _ = await _upload(app_kit, "Anthem")
    await _login(app_kit, "carol")
    setlist = await _setlist(app_kit, "Concert", piece)
    await _login(app_kit, "remover")
    assert (await app_kit.client.delete(f"/api/v1/arrangements/{piece}")).status_code == 204

    await _admin(app_kit)
    for account in (alice, remover):
        r = await _delete(app_kit, account)
        assert r.status_code == 204, r.text
    async with app_kit.sessionmaker() as s:
        entry = (await s.execute(select(SetlistItem))).scalar_one()
    assert (entry.piece_owner_id, entry.deleted_by) == (None, None)
    await _login(app_kit, "carol")
    [seen] = (await app_kit.client.get(f"/api/v1/setlists/{setlist}")).json()["items"]
    assert (seen["removed"], seen["title"], seen["removed_by"]) == ("deleted", "Anthem", None)
