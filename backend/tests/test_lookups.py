"""Background MusicBrainz lookups after a multi-file upload (openclef#42)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from openclef.config import Settings
from openclef.models.enrichment import EnrichmentJob
from openclef.models.enums import EnrichmentJobStatus as Status
from openclef.models.library import Arrangement
from openclef.models.notification import Notification
from openclef.services.lookups import TryLater, run_lookup
from openclef.services.musicbrainz import MusicBrainz
from openclef.workers import broker
from openclef.workers.tasks import look_up_piece
from tests.pdf_fixtures import make_pdf
from tests.test_musicbrainz import MOONLIGHT, FakeMusicBrainz
from tests.test_routers_lookup import _signed_in


class NothingFound(FakeMusicBrainz):
    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/artist/"):
            return httpx.Response(200, json={"artists": []})
        return httpx.Response(200, json={"count": 0, "works": []})


def musicbrainz(redis_client, fake) -> MusicBrainz:
    async def no_wait(_seconds):
        return None

    return MusicBrainz(
        redis_client,
        Settings(version="v9.9.9"),
        transport=httpx.MockTransport(fake),
        sleep=no_wait,
        slot_ms=1,
        timeout=8.0,
    )


async def _upload(kit, *, enrich=True, batch=None, **meta):
    data = {"metadata": json.dumps(meta), "enrich": "true" if enrich else "false"}
    if batch is not None:
        data["batch"] = str(batch)
    r = await kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=1), "application/pdf")},
        data=data,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _run(kit, redis_client, job_id, fake=None, attempts=6):
    async with kit.sessionmaker() as s:
        return await run_lookup(
            s,
            musicbrainz(redis_client, fake or FakeMusicBrainz()),
            uuid.UUID(job_id),
            attempts_allowed=attempts,
        )


async def _job(kit, job_id) -> EnrichmentJob:
    async with kit.sessionmaker() as s:
        return await s.get(EnrichmentJob, uuid.UUID(job_id))


async def _notifications(kit) -> list[Notification]:
    async with kit.sessionmaker() as s:
        return list(
            (
                await s.execute(select(Notification).where(Notification.kind == "lookups_finished"))
            ).scalars()
        )


def _queued() -> list[str]:
    queue = broker.queues.get("lookups")
    return [json.loads(message)["args"][0] for message in list(queue.queue)] if queue else []


# --- Uploading ------------------------------------------------------------


async def test_an_upload_asking_for_a_lookup_queues_one(app_kit):
    await _signed_in(app_kit)
    batch = uuid.uuid4()
    body = await _upload(app_kit, batch=batch, title="Moonlight Sonata", composer=["Beethoven"])
    job_id = body["enrichment_job_id"]
    assert _queued() == [job_id]
    job = await _job(app_kit, job_id)
    assert job.status == Status.PENDING and job.batch_id == batch and job.requested_by is not None


async def test_an_upload_without_a_lookup_queues_none(app_kit):
    await _signed_in(app_kit)
    body = await _upload(app_kit, enrich=False, title="Moonlight Sonata")
    assert body["enrichment_job_id"] is None
    assert _queued() == []


async def test_a_stored_default_no_longer_starts_lookups(app_kit):
    """The per-user default lost its switch: only an upload that asks gets
    a lookup, whatever is stored."""
    await _signed_in(app_kit)
    r = await app_kit.client.patch(
        "/api/v1/users/me/settings", json={"enrichment_default_enabled": True}
    )
    assert r.status_code == 200, r.text
    r = await app_kit.client.post(
        "/api/v1/arrangements/upload",
        files={"file": ("score.pdf", make_pdf(pages=1), "application/pdf")},
        data={"metadata": json.dumps({"title": "Moonlight Sonata"})},
    )
    assert r.json()["enrichment_job_id"] is None
    assert _queued() == []


async def test_the_piece_page_shows_a_lookup_under_way(app_kit):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    detail = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert detail["lookup"]["status"] == "pending"
    assert detail["lookup"]["candidates"] == []


async def test_a_lookup_lost_for_a_day_stops_showing(app_kit):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    async with app_kit.sessionmaker() as s:
        await s.execute(
            update(EnrichmentJob).values(
                created_at=datetime.now(UTC) - timedelta(days=1, minutes=1)
            )
        )
        await s.commit()
    detail = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert detail["lookup"] is None


# --- Running a lookup -------------------------------------------------------


async def test_one_match_is_kept_as_a_suggestion_without_changing_the_piece(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    fake = FakeMusicBrainz()
    assert await _run(app_kit, redis_client, body["enrichment_job_id"], fake) == Status.SUCCEEDED

    job = await _job(app_kit, body["enrichment_job_id"])
    assert job.best_candidate_id == MOONLIGHT
    assert job.candidates_jsonb[0]["id"] == MOONLIGHT and job.candidates_jsonb[0]["passes"] is True
    assert job.attempts == 1 and job.completed_at is not None
    # The work the page opens first is already in the cache.
    assert fake.paths()[-1] == f"work/{MOONLIGHT}"

    piece = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert piece["title"] == "Moonlight Sonata" and piece["musicbrainz_work_id"] is None
    assert piece["lookup"]["status"] == "succeeded"
    assert piece["lookup"]["best"] == MOONLIGHT
    assert piece["lookup"]["candidates"][0]["composer"] == ["Beethoven, Ludwig van"]


async def test_the_lookup_searches_with_the_pieces_current_details(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    piece_id = body["arrangement"]["id"]
    await app_kit.client.patch(
        f"/api/v1/arrangements/{piece_id}",
        json={
            "title": "Piano Sonata No. 14",
            "opus_catalog_number": "Op. 27 No. 2",
            "arranger": ["Liszt"],
        },
    )
    fake = FakeMusicBrainz()
    await _run(app_kit, redis_client, body["enrichment_job_id"], fake)
    query = fake.requests[1].url.params["query"]
    assert query.startswith("work:(piano sonata no 14 op 27 no 2)")


async def test_nothing_found_is_no_match_and_shows_nothing(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="My Own Tune", composer=["Nobody"])
    assert (
        await _run(app_kit, redis_client, body["enrichment_job_id"], NothingFound())
        == Status.NO_MATCH
    )
    piece = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert piece["lookup"] is None


async def test_works_not_worth_offering_are_kept_but_not_suggested(app_kit, redis_client):
    """No composer, so nothing can be trusted: the works found are kept on
    the job, the piece shows nothing and the notification counts none."""
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    assert await _run(app_kit, redis_client, body["enrichment_job_id"]) == Status.NO_MATCH
    job = await _job(app_kit, body["enrichment_job_id"])
    assert job.candidates_jsonb and job.best_candidate_id is None
    piece = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert piece["lookup"] is None
    [sent] = await _notifications(app_kit)
    assert sent.data == {"total": 1, "suggested": 0, "failed": 0}


async def test_a_finished_job_is_not_run_again(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    await _run(app_kit, redis_client, body["enrichment_job_id"])
    fake = FakeMusicBrainz()
    assert await _run(app_kit, redis_client, body["enrichment_job_id"], fake) is None
    assert fake.requests == []
    assert (await _job(app_kit, body["enrichment_job_id"])).attempts == 1


async def test_a_missing_job_is_nothing_to_do(app_kit, redis_client):
    assert await _run(app_kit, redis_client, str(uuid.uuid4())) is None


async def test_a_piece_filled_meanwhile_needs_no_lookup(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    async with app_kit.sessionmaker() as s:
        await s.execute(update(Arrangement).values(musicbrainz_work_id=uuid.UUID(MOONLIGHT)))
        await s.commit()
    fake = FakeMusicBrainz()
    assert await _run(app_kit, redis_client, body["enrichment_job_id"], fake) == Status.SUCCEEDED
    assert fake.requests == []
    job = await _job(app_kit, body["enrichment_job_id"])
    assert job.selected_candidate_id == MOONLIGHT
    piece = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert piece["lookup"] is None


async def test_a_deleted_piece_is_not_looked_up(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    async with app_kit.sessionmaker() as s:
        await s.execute(update(Arrangement).values(deleted_at=datetime.now(UTC)))
        await s.commit()
    fake = FakeMusicBrainz()
    assert await _run(app_kit, redis_client, body["enrichment_job_id"], fake) == Status.NO_MATCH
    assert fake.requests == []


async def test_busy_musicbrainz_is_tried_again_later(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    with pytest.raises(TryLater):
        await _run(
            app_kit, redis_client, body["enrichment_job_id"], FakeMusicBrainz(busy=100), attempts=2
        )
    job = await _job(app_kit, body["enrichment_job_id"])
    assert job.status == Status.PENDING and job.attempts == 1
    assert await _notifications(app_kit) == []


async def test_the_last_try_marks_the_job_failed_and_tells_the_uploader(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata")
    job_id = body["enrichment_job_id"]
    with pytest.raises(TryLater):
        await _run(app_kit, redis_client, job_id, FakeMusicBrainz(busy=100), attempts=2)
    assert (
        await _run(app_kit, redis_client, job_id, FakeMusicBrainz(busy=100), attempts=2)
        == Status.FAILED
    )
    job = await _job(app_kit, job_id)
    assert job.attempts == 2 and job.error_message
    [sent] = await _notifications(app_kit)
    assert sent.data == {"total": 1, "suggested": 0, "failed": 1}
    piece = (await app_kit.client.get(f"/api/v1/arrangements/{body['arrangement']['id']}")).json()
    assert piece["lookup"] is None


# --- The batch's notification -----------------------------------------------


async def test_the_uploader_hears_once_when_the_batch_is_done(app_kit, redis_client):
    await _signed_in(app_kit)
    batch = uuid.uuid4()
    first = await _upload(app_kit, batch=batch, title="Moonlight Sonata", composer=["Beethoven"])
    second = await _upload(app_kit, batch=batch, title="My Own Tune")
    await _run(app_kit, redis_client, first["enrichment_job_id"])
    assert await _notifications(app_kit) == []
    await _run(app_kit, redis_client, second["enrichment_job_id"], NothingFound())
    [sent] = await _notifications(app_kit)
    assert sent.data == {"total": 2, "suggested": 1, "failed": 0}
    assert sent.arrangement_id is None and sent.actor_name == "MusicBrainz"
    job = await _job(app_kit, first["enrichment_job_id"])
    assert sent.user_id == job.requested_by


async def test_a_single_lookup_names_its_piece(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    await _run(app_kit, redis_client, body["enrichment_job_id"])
    [sent] = await _notifications(app_kit)
    assert str(sent.arrangement_id) == body["arrangement"]["id"]
    assert sent.arrangement_name == "Moonlight Sonata"
    assert sent.data == {"total": 1, "suggested": 1, "failed": 0}


async def test_two_lookups_ending_together_notify_once(app_kit, redis_client):
    await _signed_in(app_kit)
    batch = uuid.uuid4()
    jobs = [
        (
            await _upload(
                app_kit, batch=batch, title=f"Moonlight Sonata {n}", composer=["Beethoven"]
            )
        )["enrichment_job_id"]
        for n in range(8)
    ]
    await asyncio.gather(*(_run(app_kit, redis_client, job_id) for job_id in jobs))
    assert len(await _notifications(app_kit)) == 1


# --- Answering a suggestion -------------------------------------------------


async def test_dismissing_puts_the_suggestion_away(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    piece_id = body["arrangement"]["id"]
    await _run(app_kit, redis_client, body["enrichment_job_id"])
    r = await app_kit.client.post(f"/api/v1/arrangements/{piece_id}/lookup/dismiss")
    assert r.status_code == 204
    piece = (await app_kit.client.get(f"/api/v1/arrangements/{piece_id}")).json()
    assert piece["lookup"] is None and piece["title"] == "Moonlight Sonata"
    job = await _job(app_kit, body["enrichment_job_id"])
    assert job.dismissed_at is not None and job.selected_candidate_id is None
    # Nothing left: still fine.
    r = await app_kit.client.post(f"/api/v1/arrangements/{piece_id}/lookup/dismiss")
    assert r.status_code == 204


async def test_dismissing_needs_a_piece_you_can_see(app_kit):
    await _signed_in(app_kit)
    r = await app_kit.client.post(f"/api/v1/arrangements/{uuid.uuid4()}/lookup/dismiss")
    assert r.status_code == 404


async def test_filling_from_musicbrainz_answers_the_suggestion(app_kit, redis_client):
    await _signed_in(app_kit)
    body = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    piece_id = body["arrangement"]["id"]
    await _run(app_kit, redis_client, body["enrichment_job_id"])
    r = await app_kit.client.post(
        f"/api/v1/arrangements/{piece_id}/musicbrainz",
        json={"work_id": MOONLIGHT, "fields": ["key_signature"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["lookup"] is None
    job = await _job(app_kit, body["enrichment_job_id"])
    assert job.selected_candidate_id == MOONLIGHT and job.dismissed_at is None
    listed = (await app_kit.client.get("/api/v1/arrangements", params={"suggested": "true"})).json()
    assert listed["items"] == []


async def test_the_library_lists_pieces_with_a_suggestion_waiting(app_kit, redis_client):
    await _signed_in(app_kit)
    found = await _upload(app_kit, title="Moonlight Sonata", composer=["Beethoven"])
    await _upload(app_kit, enrich=False, title="Unlooked")
    nothing = await _upload(app_kit, title="My Own Tune")
    await _run(app_kit, redis_client, found["enrichment_job_id"])
    await _run(app_kit, redis_client, nothing["enrichment_job_id"], NothingFound())

    listed = (await app_kit.client.get("/api/v1/arrangements", params={"suggested": "true"})).json()
    assert [item["id"] for item in listed["items"]] == [found["arrangement"]["id"]]
    assert (await app_kit.client.get("/api/v1/arrangements")).json()["total"] == 3

    await app_kit.client.post(f"/api/v1/arrangements/{found['arrangement']['id']}/lookup/dismiss")
    listed = (await app_kit.client.get("/api/v1/arrangements", params={"suggested": "true"})).json()
    assert listed["items"] == []


# --- The worker's retry rule -------------------------------------------------


def test_the_worker_retries_busy_lookups_and_a_few_other_failures():
    retry_when = look_up_piece.options["retry_when"]
    assert retry_when(9, TryLater("x")) is True
    assert retry_when(2, RuntimeError("db restarting")) is True
    assert retry_when(3, RuntimeError("db restarting")) is False


# --- Retries running out (openclef#100) -------------------------------------


def test_lookup_retries_follow_one_rule_and_end_in_giving_up():
    from openclef.workers.tasks import _retry_lookup

    options = look_up_piece.options
    # Dramatiq ignores max_retries once retry_when is set: don't pretend.
    assert "max_retries" not in options
    assert options["on_retry_exhausted"] == "lookup_gave_up"
    assert broker.get_actor("lookup_gave_up") is not None
    assert _retry_lookup(50, TryLater("busy")) is True
    assert [_retry_lookup(n, RuntimeError("db down")) for n in range(5)] == [
        True,
        True,
        True,
        False,
        False,
    ]


async def test_a_lookup_that_ran_out_of_retries_fails_and_its_batch_is_reported(
    app_kit, redis_client
):
    from openclef.services.lookups import give_up

    await _signed_in(app_kit)
    batch = uuid.uuid4()
    first = await _upload(app_kit, batch=batch, title="Moonlight Sonata", composer=["Beethoven"])
    second = await _upload(app_kit, batch=batch, title="My Own Tune")
    await _run(app_kit, redis_client, first["enrichment_job_id"])
    # The second's worker crashed mid-run and Dramatiq gave up: it was left
    # RUNNING, and the batch never reported.
    async with app_kit.sessionmaker() as s:
        await s.execute(
            update(EnrichmentJob)
            .where(EnrichmentJob.id == uuid.UUID(second["enrichment_job_id"]))
            .values(status=Status.RUNNING, attempts=1)
        )
        await s.commit()
    assert await _notifications(app_kit) == []

    async with app_kit.sessionmaker() as s:
        assert (
            await give_up(s, uuid.UUID(second["enrichment_job_id"]), error="kept failing")
            == Status.FAILED
        )
    job = await _job(app_kit, second["enrichment_job_id"])
    assert (job.status, job.error_message) == (Status.FAILED, "kept failing")
    (note,) = await _notifications(app_kit)
    assert note.data["total"] == 2 and note.data["failed"] == 1

    async with app_kit.sessionmaker() as s:  # once only
        assert await give_up(s, uuid.UUID(second["enrichment_job_id"]), error="again") is None
