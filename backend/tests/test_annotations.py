"""Annotation layers (openclef#59): saving, conflicts, validation, and who
sees whose notes. Private layers are the author's alone, admins included;
general layers reach everyone who can open the part, while their author
still can."""
from __future__ import annotations

import io
import json

import pytest
from pypdf import PdfReader
from sqlalchemy import delete, func, select

from openclef.auth.hashing import hash_password
from openclef.models.annotation import AnnotationRevision
from openclef.models.enums import UserRole
from openclef.models.sharing import SetlistShare
from openclef.models.user import User
from openclef.schemas import ANNOTATION_REVISIONS_KEPT
from tests.pdf_fixtures import make_pdf
from tests.sharing import share_library, share_setlist

PASSWORD = "hunter2hunter2"


def stroke(x: float = 10, tool: str = "pen", color: str = "black") -> dict:
    return {"tool": tool, "color": color, "width": 1.5, "points": [x, 20, x + 5, 25.5, x + 9, 30]}


async def _user(kit, username, role=UserRole.USER) -> User:
    async with kit.sessionmaker() as s:
        user = User(username=username, password_hash=hash_password(PASSWORD), role=role)
        s.add(user)
        await s.commit()
        return user


async def _login(kit, username):
    await kit.client.post("/api/v1/auth/logout")
    r = await kit.client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text


async def _upload(kit, title="Trio"):
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=2), "application/pdf")},
        data={"metadata": json.dumps({"title": title, "composer": ["Composer"]})},
    )
    assert r.status_code == 201, r.text
    return r.json()["arrangement"]["id"], r.json()["part"]["id"]


async def _save(kit, part, page=1, visibility="private", strokes=None, parent=None):
    return await kit.client.put(
        f"/api/v1/parts/{part}/annotations/{page}/{visibility}",
        json={"parent_revision_id": parent, "strokes": [stroke()] if strokes is None else strokes},
    )


async def _layers(kit, part):
    r = await kit.client.get(f"/api/v1/parts/{part}/annotations")
    assert r.status_code == 200, r.text
    return {(layer["author_username"], layer["page_number"], layer["visibility"]): layer for layer in r.json()}


@pytest.fixture
async def alice_part(app_kit):
    await _user(app_kit, "alice")
    await _login(app_kit, "alice")
    _, part = await _upload(app_kit)
    return part


async def test_save_and_read_back(app_kit, alice_part):
    r = await _save(app_kit, alice_part, strokes=[stroke(), stroke(40, "highlighter", "yellow")])
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["mine"] is True and saved["revision_id"]
    layers = await _layers(app_kit, alice_part)
    layer = layers[("alice", 1, "private")]
    assert layer["revision_id"] == saved["revision_id"]
    assert [s["tool"] for s in layer["strokes"]] == ["pen", "highlighter"]
    assert layer["strokes"][0]["points"] == [10, 20, 15, 25.5, 19, 30]


async def test_a_page_holds_a_private_and_a_general_layer(app_kit, alice_part):
    assert (await _save(app_kit, alice_part, visibility="private")).status_code == 200
    assert (await _save(app_kit, alice_part, visibility="general")).status_code == 200
    assert set(await _layers(app_kit, alice_part)) == {("alice", 1, "private"), ("alice", 1, "general")}


async def test_a_stale_save_is_refused(app_kit, alice_part):
    first = (await _save(app_kit, alice_part)).json()["revision_id"]
    # Another device saved on top of the first revision.
    second = await _save(app_kit, alice_part, strokes=[stroke(50)], parent=first)
    assert second.status_code == 200
    # This device still thinks the first one is current.
    stale = await _save(app_kit, alice_part, strokes=[stroke(90)], parent=first)
    assert stale.status_code == 409 and stale.json()["detail"] == "annotation_changed"
    # So does a device that thinks the page was never saved.
    assert (await _save(app_kit, alice_part)).status_code == 409
    layer = (await _layers(app_kit, alice_part))[("alice", 1, "private")]
    assert layer["revision_id"] == second.json()["revision_id"]
    assert layer["strokes"][0]["points"][0] == 50


async def test_a_first_save_naming_a_parent_is_refused(app_kit, alice_part):
    other = (await _save(app_kit, alice_part, page=2)).json()["revision_id"]
    assert (await _save(app_kit, alice_part, page=1, parent=other)).status_code == 409


async def test_history_is_kept_to_a_limit(app_kit, alice_part):
    parent = None
    for x in range(ANNOTATION_REVISIONS_KEPT + 5):
        r = await _save(app_kit, alice_part, strokes=[stroke(x)], parent=parent)
        assert r.status_code == 200, r.text
        parent = r.json()["revision_id"]
    async with app_kit.sessionmaker() as s:
        count = await s.scalar(select(func.count()).select_from(AnnotationRevision))
        newest = await s.get(AnnotationRevision, parent)
    assert count == ANNOTATION_REVISIONS_KEPT
    assert newest is not None
    # Erasing everything is a save like any other.
    assert (await _save(app_kit, alice_part, strokes=[], parent=parent)).json()["strokes"] == []


@pytest.mark.parametrize(
    "bad",
    [
        {"tool": "eraser"},
        {"color": "purple"},
        {"width": 0},
        {"width": 101},
        {"points": [1, 2, 3]},
        {"points": [1]},
        {"points": [-1, 5]},
        {"points": [5, 14_401]},
        {"extra": True},
    ],
)
async def test_strokes_are_validated(app_kit, alice_part, bad):
    r = await _save(app_kit, alice_part, strokes=[{**stroke(), **bad}])
    assert r.status_code == 422, (bad, r.text)


async def test_only_pages_of_the_part(app_kit, alice_part):
    assert (await _save(app_kit, alice_part, page=3)).json()["detail"] == "page_out_of_range"
    assert (await _save(app_kit, alice_part, page=0)).status_code == 422
    assert (await _save(app_kit, alice_part, visibility="public")).status_code == 422


async def test_who_sees_whose_notes(app_kit, alice_part):
    """Alice owns the piece and shares her library with Bob. Carol is a
    stranger, Dana an admin."""
    alice = (await app_kit.client.get("/api/v1/auth/me")).json()
    bob = await _user(app_kit, "bob")
    await _user(app_kit, "carol")
    await _user(app_kit, "dana", UserRole.ADMIN)
    await share_library(app_kit, alice["id"], bob.id)
    await _save(app_kit, alice_part, visibility="private")
    await _save(app_kit, alice_part, visibility="general")

    await _login(app_kit, "bob")
    seen = await _layers(app_kit, alice_part)
    assert set(seen) == {("alice", 1, "general")}
    assert seen[("alice", 1, "general")]["mine"] is False
    # Bob writes his own layers; he can't touch Alice's.
    assert (await _save(app_kit, alice_part, visibility="general", strokes=[stroke(70)])).status_code == 200
    assert (await _save(app_kit, alice_part, visibility="private")).status_code == 200

    await _login(app_kit, "carol")
    assert (await app_kit.client.get(f"/api/v1/parts/{alice_part}/annotations")).status_code == 404
    assert (await _save(app_kit, alice_part)).status_code == 404

    await _login(app_kit, "dana")
    # Being an admin opens nothing: Dana is a stranger here.
    assert (await app_kit.client.get(f"/api/v1/parts/{alice_part}/annotations")).status_code == 404

    await _login(app_kit, "alice")
    assert set(await _layers(app_kit, alice_part)) == {
        ("alice", 1, "private"),
        ("alice", 1, "general"),
        ("bob", 1, "general"),
    }


async def test_general_notes_stop_when_their_author_loses_the_piece(app_kit, alice_part):
    """Bob reaches Alice's piece through a setlist she shares with him. His
    general notes show while he has it, and stop when the share goes."""
    r = await app_kit.client.post("/api/v1/setlists", json={"name": "Recital"})
    setlist = r.json()["id"]
    arrangement = (await app_kit.client.get("/api/v1/arrangements")).json()["items"][0]["id"]
    await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": arrangement})
    bob = await _user(app_kit, "bob")
    await share_setlist(app_kit, setlist, user_id=bob.id)

    await _login(app_kit, "bob")
    assert (await _save(app_kit, alice_part, visibility="general")).status_code == 200
    await _login(app_kit, "alice")
    assert ("bob", 1, "general") in await _layers(app_kit, alice_part)

    async with app_kit.sessionmaker() as s:
        await s.execute(delete(SetlistShare).where(SetlistShare.user_id == bob.id))
        await s.commit()
    assert ("bob", 1, "general") not in await _layers(app_kit, alice_part)


async def test_deleting_an_account_deletes_its_notes(app_kit, alice_part):
    """Through the admin's account deletion, the path the app uses."""
    alice = (await app_kit.client.get("/api/v1/auth/me")).json()
    bob = await _user(app_kit, "bob")
    await _user(app_kit, "dana", UserRole.ADMIN)
    await share_library(app_kit, alice["id"], bob.id)
    await _login(app_kit, "bob")
    await _save(app_kit, alice_part, visibility="general")
    await _save(app_kit, alice_part, visibility="private")
    await _login(app_kit, "dana")
    r = await app_kit.client.request("DELETE", f"/api/v1/users/{bob.id}")
    assert r.status_code == 204, r.text
    async with app_kit.sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(AnnotationRevision)) == 0
    await _login(app_kit, "alice")
    assert await _layers(app_kit, alice_part) == {}


# Export with notes (openclef#67). Each layer is drawn in its own colour, so
# the colours in the exported page's content say which layers went in.
RGB = {"red": "0.7529 0.149 0.1765", "blue": "0.1216 0.3725 0.749", "green": "0.1176 0.5412 0.298", "pink": "0.8784 0.3373 0.6078"}


async def _export(kit, part, **flags):
    query = "&".join(f"{name}=true" for name, on in flags.items() if on)
    return await kit.client.get(f"/api/v1/parts/{part}/export?{query}")


def _colours(pdf: bytes, page: int = 0) -> list[str]:
    """The note colours on a page, in the order they are drawn."""
    contents = PdfReader(io.BytesIO(pdf)).pages[page].get_contents()
    data = contents.get_data().decode("latin-1") if contents is not None else ""
    found = [(data.index(rgb), name) for name, rgb in RGB.items() if rgb in data]
    return [name for _, name in sorted(found)]


async def test_export_draws_the_chosen_layers(app_kit, alice_part):
    """Alice: private red, general blue. Bob: general green, private pink."""
    alice = (await app_kit.client.get("/api/v1/auth/me")).json()
    bob = await _user(app_kit, "bob")
    await share_library(app_kit, alice["id"], bob.id)
    await _save(app_kit, alice_part, visibility="private", strokes=[stroke(color="red")])
    await _save(app_kit, alice_part, visibility="general", strokes=[stroke(color="blue")])
    await _login(app_kit, "bob")
    await _save(app_kit, alice_part, visibility="general", strokes=[stroke(color="green")])
    await _save(app_kit, alice_part, visibility="private", strokes=[stroke(color="pink")])

    await _login(app_kit, "alice")
    r = await _export(app_kit, alice_part, mine_private=True, mine_general=True, others=True)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith('attachment; filename="')
    assert "(notes).pdf" in r.headers["content-disposition"]
    # Others' notes under one's own, as in the viewer.
    assert _colours(r.content) == ["green", "blue", "red"]
    assert _colours((await _export(app_kit, alice_part, mine_private=True)).content) == ["red"]
    assert _colours((await _export(app_kit, alice_part, mine_general=True)).content) == ["blue"]
    assert _colours((await _export(app_kit, alice_part, others=True)).content) == ["green"]
    assert _colours((await _export(app_kit, alice_part)).content) == []

    # Bob never gets Alice's private notes, whatever he asks for.
    await _login(app_kit, "bob")
    r = await _export(app_kit, alice_part, mine_private=True, mine_general=True, others=True)
    assert _colours(r.content) == ["blue", "green", "pink"]


async def test_export_follows_who_can_open_the_piece(app_kit, alice_part):
    """A stranger can't export, an admin no more than anyone; a
    general layer whose author lost the piece is left out."""
    r = await app_kit.client.post("/api/v1/setlists", json={"name": "Recital"})
    setlist = r.json()["id"]
    arrangement = (await app_kit.client.get("/api/v1/arrangements")).json()["items"][0]["id"]
    await app_kit.client.post(f"/api/v1/setlists/{setlist}/items", json={"arrangement_id": arrangement})
    bob = await _user(app_kit, "bob")
    await _user(app_kit, "carol")
    await _user(app_kit, "dana", UserRole.ADMIN)
    await share_setlist(app_kit, setlist, user_id=bob.id)
    await _save(app_kit, alice_part, visibility="private", strokes=[stroke(color="red")])
    await _login(app_kit, "bob")
    await _save(app_kit, alice_part, visibility="general", strokes=[stroke(color="green")])

    await _login(app_kit, "carol")
    assert (await _export(app_kit, alice_part, others=True)).status_code == 404
    await _login(app_kit, "dana")
    assert (await _export(app_kit, alice_part, others=True)).status_code == 404
    await _login(app_kit, "bob")
    assert _colours((await _export(app_kit, alice_part, mine_general=True)).content) == ["green"]

    async with app_kit.sessionmaker() as s:
        await s.execute(delete(SetlistShare).where(SetlistShare.user_id == bob.id))
        await s.commit()
    await _login(app_kit, "alice")
    assert _colours((await _export(app_kit, alice_part, mine_private=True, others=True)).content) == ["red"]
