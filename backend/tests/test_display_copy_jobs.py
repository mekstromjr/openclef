"""Viewing copies (openclef#87): the worker job, /file, deletes, backfill."""

from __future__ import annotations

import io
import json
import uuid

from pypdf import PdfReader
from sqlalchemy import update

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.library import Part
from openclef.models.user import User
from openclef.workers import broker
from openclef.workers.backfill_display import queue_undecided
from openclef.workers.tasks import generate_display_copy
from tests.factories import purge_after_retention
from tests.pdf_fixtures import make_pdf, make_scan_pdf
from tests.storage_keys import with_keys

PASSWORD = "hunter2hunter2"


async def _admin_upload(kit, pdf: bytes) -> dict:
    async with kit.sessionmaker() as s:
        s.add(User(username="boss", password_hash=hash_password(PASSWORD), role=UserRole.ADMIN))
        await s.commit()
    r = await kit.client.post("/api/v1/auth/login", json={"username": "boss", "password": PASSWORD})
    assert r.status_code == 200
    r = await kit.client.post(
        "/api/v1/arrangements/upload", files={"file": ("scan.pdf", pdf, "application/pdf")}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _queued(queue_name: str) -> list[str]:
    queue = broker.queues.get(queue_name)
    return [json.loads(message)["args"][0] for message in list(queue.queue)] if queue else []


async def _part(kit, part_id: str) -> Part:
    async with kit.sessionmaker() as s:
        return await s.get(Part, uuid.UUID(part_id))


async def test_upload_queues_the_display_job(app_kit):
    body = await _admin_upload(app_kit, make_pdf())
    assert _queued("display") == [body["part"]["id"]]


async def test_an_oversized_scan_is_viewed_small_and_downloaded_whole(app_kit):
    original = make_scan_pdf(1200)
    part = (await _admin_upload(app_kit, original))["part"]
    # Before the job: the original, as always.
    r = await app_kit.client.get(f"/api/v1/parts/{part['id']}/file")
    assert r.content == original

    assert await generate_display_copy(uuid.UUID(part["id"])) is True
    row = await _part(app_kit, part["id"])
    assert row.display_storage_key == f"display/{part['id']}.pdf"
    assert row.display_left_oversized is False

    viewed = await app_kit.client.get(f"/api/v1/parts/{part['id']}/file")
    assert viewed.status_code == 200
    assert (
        viewed.headers["content-length"] == str(row.display_size_bytes) == str(len(viewed.content))
    )
    image = next(
        iter(PdfReader(io.BytesIO(viewed.content)).pages[0]["/Resources"]["/XObject"].values())
    )
    assert image.get_object()["/Width"] == 300

    downloaded = await app_kit.client.get(
        f"/api/v1/parts/{part['id']}/file", params={"download": "1"}
    )
    assert downloaded.content == original
    assert downloaded.headers["content-length"] == str(len(original))


async def test_a_scan_that_fits_is_viewed_as_it_is(app_kit):
    original = make_scan_pdf(400)
    part = (await _admin_upload(app_kit, original))["part"]
    assert await generate_display_copy(uuid.UUID(part["id"])) is True
    row = await _part(app_kit, part["id"])
    assert (row.display_storage_key, row.display_size_bytes) == (
        row.storage_key,
        row.file_size_bytes,
    )
    assert not await app_kit.storage.exists(f"display/{part['id']}.pdf")
    assert (await app_kit.client.get(f"/api/v1/parts/{part['id']}/file")).content == original


async def test_a_pdf_that_cant_be_rewritten_is_viewed_as_it_is(app_kit, monkeypatch):
    import openclef.workers.tasks as tasks

    def broken(*args, **kwargs):
        raise ValueError("damaged")

    monkeypatch.setattr(tasks, "build_display_copy", broken)
    part = (await _admin_upload(app_kit, make_scan_pdf(1200)))["part"]
    assert await generate_display_copy(uuid.UUID(part["id"])) is True
    row = await _part(app_kit, part["id"])
    assert row.display_storage_key == row.storage_key
    # Nothing says it's light, so the player won't draw it ahead (#91).
    assert row.display_left_oversized is True


async def test_images_left_full_size_are_recorded(app_kit, monkeypatch):
    """openclef#91: an encoding the worker can't decode (JBIG2, say)
    leaves the image full size, and the part says so."""
    import openclef.workers.tasks as tasks
    from openclef.services.display_copy import Result

    monkeypatch.setattr(
        tasks, "build_display_copy", lambda *a, **k: Result(skipped={"encoding": 1})
    )
    part = (await _admin_upload(app_kit, make_scan_pdf(1200)))["part"]
    assert await generate_display_copy(uuid.UUID(part["id"])) is True
    row = await _part(app_kit, part["id"])
    assert row.display_storage_key == row.storage_key
    assert row.display_left_oversized is True


async def test_a_decided_part_is_left(app_kit):
    part = await with_keys(app_kit, (await _admin_upload(app_kit, make_scan_pdf(1200)))["part"])
    async with app_kit.sessionmaker() as s:
        await s.execute(
            update(Part)
            .where(Part.id == uuid.UUID(part["id"]))
            .values(
                display_storage_key=part["storage_key"], display_size_bytes=part["file_size_bytes"]
            )
        )
        await s.commit()
    assert await generate_display_copy(uuid.UUID(part["id"])) is True
    assert not await app_kit.storage.exists(f"display/{part['id']}.pdf")


async def test_a_deleted_part_is_a_no_op(app_kit):
    await _admin_upload(app_kit, make_pdf())
    assert await generate_display_copy(uuid.uuid4()) is False


async def test_deleting_a_part_or_piece_removes_its_copy(app_kit):
    body = await _admin_upload(app_kit, make_scan_pdf(1200))
    arrangement_id, part = body["arrangement"]["id"], body["part"]
    await generate_display_copy(uuid.UUID(part["id"]))
    copy = f"display/{part['id']}.pdf"
    assert await app_kit.storage.exists(copy)
    r = await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}/parts/{part['id']}")
    assert r.status_code == 204
    await purge_after_retention(app_kit)
    assert not await app_kit.storage.exists(copy)

    r = await app_kit.client.post(
        f"/api/v1/arrangements/{arrangement_id}/parts",
        files={"file": ("again.pdf", make_scan_pdf(1200), "application/pdf")},
    )
    second = r.json()
    await generate_display_copy(uuid.UUID(second["id"]))
    copy = f"display/{second['id']}.pdf"
    assert await app_kit.storage.exists(copy)
    r = await app_kit.client.delete(f"/api/v1/arrangements/{arrangement_id}")
    assert r.status_code == 204
    assert await app_kit.storage.exists(copy)
    await purge_after_retention(app_kit)
    assert not await app_kit.storage.exists(copy)


async def test_backfill_queues_only_undecided_parts(app_kit):
    body = await _admin_upload(app_kit, make_pdf())
    decided = body["part"]
    r = await app_kit.client.post(
        f"/api/v1/arrangements/{body['arrangement']['id']}/parts",
        files={"file": ("b.pdf", make_pdf(), "application/pdf")},
    )
    undecided = r.json()
    await generate_display_copy(uuid.UUID(decided["id"]))
    broker.flush_all()
    assert await queue_undecided() == 1
    assert _queued("display") == [undecided["id"]]


async def test_setlist_entries_give_the_size_the_viewer_gets(app_kit):
    """A device that saved the original sees the size change and fetches
    the lighter copy when the setlist is saved again."""
    body = await _admin_upload(app_kit, make_scan_pdf(1200))
    part = body["part"]
    r = await app_kit.client.post("/api/v1/setlists", json={"name": "Concert"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = await app_kit.client.post(
        f"/api/v1/setlists/{sid}/items", json={"arrangement_id": body["arrangement"]["id"]}
    )
    assert r.status_code in (200, 201), r.text

    async def view_bytes() -> int:
        detail = (await app_kit.client.get(f"/api/v1/setlists/{sid}")).json()
        return detail["items"][0]["view_bytes"]

    assert await view_bytes() == part["file_size_bytes"]
    await generate_display_copy(uuid.UUID(part["id"]))
    row = await _part(app_kit, part["id"])
    assert await view_bytes() == row.display_size_bytes != part["file_size_bytes"]


async def test_setlist_entries_say_when_the_viewing_copy_is_decided(app_kit):
    """openclef#90: the player doesn't draw a piece ahead while its copy is
    still being made."""
    body = await _admin_upload(app_kit, make_scan_pdf(1200))
    sid = (await app_kit.client.post("/api/v1/setlists", json={"name": "Concert"})).json()["id"]
    await app_kit.client.post(
        f"/api/v1/setlists/{sid}/items", json={"arrangement_id": body["arrangement"]["id"]}
    )

    async def ready() -> bool:
        return (await app_kit.client.get(f"/api/v1/setlists/{sid}")).json()["items"][0][
            "view_ready"
        ]

    assert await ready() is False
    await generate_display_copy(uuid.UUID(body["part"]["id"]))
    assert await ready() is True


async def test_setlist_entries_arent_ready_when_images_were_left_full_size(app_kit, monkeypatch):
    """openclef#91: decided, but still too heavy to draw ahead."""
    import openclef.workers.tasks as tasks
    from openclef.services.display_copy import Result

    monkeypatch.setattr(tasks, "build_display_copy", lambda *a, **k: Result(skipped={"masked": 2}))
    body = await _admin_upload(app_kit, make_scan_pdf(1200))
    sid = (await app_kit.client.post("/api/v1/setlists", json={"name": "Concert"})).json()["id"]
    await app_kit.client.post(
        f"/api/v1/setlists/{sid}/items", json={"arrangement_id": body["arrangement"]["id"]}
    )
    await generate_display_copy(uuid.UUID(body["part"]["id"]))
    item = (await app_kit.client.get(f"/api/v1/setlists/{sid}")).json()["items"][0]
    assert item["view_ready"] is False


# --- No transaction held during the work (openclef#100) -----------------


async def _idle_transactions(kit) -> int:
    from sqlalchemy import text

    async with kit.sessionmaker() as s:
        return (
            await s.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                    "AND state LIKE 'idle in transaction%'"
                )
            )
        ).scalar_one()


def _watch_uploads(monkeypatch, kit, seen: list[int]):
    """Wrap the job's storage so each upload, which comes after the
    download and the render, records the transactions left open."""
    from openclef.workers import tasks

    real_build = tasks.build_storage

    def build():
        storage = real_build()
        real_put = storage.put

        async def put(key, body):
            seen.append(await _idle_transactions(kit))
            return await real_put(key, body)

        storage.put = put
        return storage

    monkeypatch.setattr(tasks, "build_storage", build)


async def test_the_display_job_holds_no_transaction_while_it_works(app_kit, monkeypatch):
    part = (await _admin_upload(app_kit, make_scan_pdf(1200)))["part"]
    seen: list[int] = []
    _watch_uploads(monkeypatch, app_kit, seen)
    assert await generate_display_copy(uuid.UUID(part["id"])) is True
    assert seen == [0]


async def test_the_thumbnail_job_holds_no_transaction_while_it_works(app_kit, monkeypatch):
    from openclef.workers.tasks import generate_thumbnail

    part = (await _admin_upload(app_kit, make_pdf()))["part"]
    seen: list[int] = []
    _watch_uploads(monkeypatch, app_kit, seen)
    assert await generate_thumbnail(uuid.UUID(part["id"])) is True
    assert seen == [0]
