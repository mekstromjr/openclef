"""The MusicBrainz client: one request a second, caching, retries and the
deadline (openclef#42). MusicBrainz itself is a canned transport here, so
CI never calls the real service."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest

from openclef.config import Settings
from openclef.services.musicbrainz import (
    MAX_ATTEMPTS,
    SLOT_KEY,
    SLOT_MS,
    LookupUnavailable,
    MusicBrainz,
    WorkNotFound,
)
from openclef.services.work_match import Wanted

FIXTURES = Path(__file__).parent / "fixtures" / "musicbrainz"
MOONLIGHT = "d754d820-2036-39f6-9fd5-636cda85b3b2"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


class FakeMusicBrainz:
    """Answers like MusicBrainz from the fixtures and records each request.
    `busy` answers that many requests with a 503 first."""

    def __init__(self, busy: int = 0, works_by_artist: bool = True):
        self.requests: list[httpx.Request] = []
        self.busy = busy
        self.works_by_artist = works_by_artist

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.busy:
            self.busy -= 1
            return httpx.Response(
                503, json={"error": "The MusicBrainz web server is currently busy."}
            )
        path, query = request.url.path, request.url.params.get("query", "")
        if path.endswith("/artist/"):
            return httpx.Response(200, json=fixture("artist-beethoven"))
        if path.endswith("/work/"):
            if "arid:" in query and not self.works_by_artist:
                return httpx.Response(200, json={"count": 0, "works": []})
            if "arid:" in query:
                return httpx.Response(200, json=fixture("search-sonata-27-2-beethoven"))
            return httpx.Response(200, json=fixture("search-moonlight-sonata"))
        if path.endswith(f"/work/{MOONLIGHT}"):
            return httpx.Response(200, json=fixture("work-moonlight"))
        return httpx.Response(404, json={"error": "Not Found"})

    def paths(self) -> list[str]:
        return [r.url.path.rsplit("/ws/2/", 1)[-1] for r in self.requests]


def client(
    redis_client, fake, *, timeout: float = 8.0, sleep=None, slot_ms: int = 1
) -> MusicBrainz:
    settings = Settings(lookup_timeout_seconds=timeout, version="v9.9.9")

    async def no_wait(_seconds):
        return None

    return MusicBrainz(
        redis_client,
        settings,
        transport=httpx.MockTransport(fake),
        sleep=sleep or no_wait,
        slot_ms=slot_ms,
    )


@pytest.fixture(autouse=True)
async def _free_slot(redis_client):
    # Tests that don't measure the slot shouldn't wait for one.
    await redis_client.delete(SLOT_KEY)


async def test_search_resolves_the_composer_then_finds_the_work(redis_client):
    fake = FakeMusicBrainz()
    found = await client(redis_client, fake).search(Wanted("Moonlight Sonata", ["Beethoven"]))
    assert found.best is not None and found.best.id == MOONLIGHT
    assert fake.paths() == ["artist/", "work/"]
    assert fake.requests[1].url.params["limit"] == "25"
    query = fake.requests[1].url.params["query"]
    assert query.startswith("work:(moonlight sonata") and "arid:(1f9df192" in query


async def test_requests_name_the_application(redis_client):
    fake = FakeMusicBrainz()
    await client(redis_client, fake).search(Wanted("Moonlight Sonata", ["Beethoven"]))
    agent = fake.requests[0].headers["user-agent"]
    assert agent.startswith("OpenClef/v9.9.9 (") and "github.com" in agent


async def test_no_work_by_that_composer_falls_back_to_the_title(redis_client):
    fake = FakeMusicBrainz(works_by_artist=False)
    found = await client(redis_client, fake).search(Wanted("Moonlight Sonata", ["Beethoven"]))
    assert fake.paths() == ["artist/", "work/", "work/"]
    assert "arid:" not in fake.requests[2].url.params["query"]
    assert found.candidates


async def test_works_by_the_composer_with_another_title_fall_back_to_the_title(redis_client):
    """The composer resolved, but none of their works has this title (a
    piece of your own): the title search decides the list."""
    fake = FakeMusicBrainz()
    found = await client(redis_client, fake).search(Wanted("Carol of the Bells", ["Beethoven"]))
    assert fake.paths() == ["artist/", "work/", "work/"]
    assert found.best is None


async def test_a_different_person_with_the_surname_is_not_the_composer(redis_client):
    fake = FakeMusicBrainz()
    await client(redis_client, fake).search(Wanted("Moonlight Sonata", ["Beethoven, Karl"]))
    # Ludwig van is the only Beethoven the fixture offers: no arid search.
    assert fake.paths() == ["artist/", "work/"]
    assert "arid:" not in fake.requests[1].url.params["query"]


async def test_deadline_is_shared_by_the_whole_lookup(redis_client):
    """Retries stop when the time is up, even with attempts left."""
    now = [0.0]

    async def tick(seconds):
        now[0] += seconds

    fake = FakeMusicBrainz(busy=10)
    lookup = MusicBrainz(
        redis_client,
        Settings(lookup_timeout_seconds=2.0),
        transport=httpx.MockTransport(fake),
        sleep=tick,
        clock=lambda: now[0],
        slot_ms=1,
    )
    with pytest.raises(LookupUnavailable):
        await lookup.search(Wanted("Moonlight Sonata", []))
    assert len(fake.requests) == 2


async def test_no_composer_searches_the_title_alone(redis_client):
    fake = FakeMusicBrainz()
    found = await client(redis_client, fake).search(Wanted("Moonlight Sonata", []))
    assert fake.paths() == ["work/"]
    assert found.best is None


async def test_answers_are_cached(redis_client):
    fake = FakeMusicBrainz()
    lookup = client(redis_client, fake)
    await lookup.search(Wanted("Moonlight Sonata", ["Beethoven"]))
    await lookup.search(Wanted("Moonlight Sonata", ["Beethoven"]))
    assert len(fake.requests) == 2
    ttls = [
        await redis_client.ttl(k)
        for k in await redis_client.keys("openclef:musicbrainz:*")
        if k != SLOT_KEY.encode()
    ]
    assert ttls and all(0 < t <= 24 * 3600 for t in ttls)


async def test_a_busy_answer_is_retried_once(redis_client):
    fake = FakeMusicBrainz(busy=1)
    found = await client(redis_client, fake).search(Wanted("Moonlight Sonata", []))
    assert len(fake.requests) == 2
    assert found.candidates


async def test_busy_answers_are_asked_again_until_one_comes(redis_client):
    pauses: list[float] = []

    async def note(seconds):
        pauses.append(seconds)

    fake = FakeMusicBrainz(busy=3)
    found = await client(redis_client, fake, sleep=note).search(Wanted("Moonlight Sonata", []))
    assert len(fake.requests) == 4
    # A little longer each time.
    assert [p for p in pauses if p >= 1] == [1.0, 1.5, 2.25]
    assert found.candidates


async def test_busy_every_time_is_unavailable_and_not_cached(redis_client):
    fake = FakeMusicBrainz(busy=MAX_ATTEMPTS)
    lookup = client(redis_client, fake)
    with pytest.raises(LookupUnavailable):
        await lookup.search(Wanted("Moonlight Sonata", []))
    assert await redis_client.keys("openclef:musicbrainz:[0-9a-f]*") == []
    # The next lookup asks again rather than remembering the failure.
    await lookup.search(Wanted("Moonlight Sonata", []))
    assert len(fake.requests) == MAX_ATTEMPTS + 1


async def test_unreachable_is_unavailable(redis_client):
    def down(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LookupUnavailable):
        await client(redis_client, down).search(Wanted("Moonlight Sonata", []))


async def test_an_error_body_is_not_an_answer(redis_client):
    def odd(request):
        return httpx.Response(200, json={"error": "Invalid query"})

    with pytest.raises(LookupUnavailable):
        await client(redis_client, odd).search(Wanted("Moonlight Sonata", []))


async def test_a_work_gives_its_proposal(redis_client):
    fake = FakeMusicBrainz()
    found = await client(redis_client, fake).work(MOONLIGHT)
    assert found["fields"]["key_signature"] == "C# minor"
    assert fake.requests[0].url.params["inc"] == "artist-rels url-rels aliases"
    ttls = [
        await redis_client.ttl(k) for k in await redis_client.keys("openclef:musicbrainz:[0-9a-f]*")
    ]
    assert ttls and all(24 * 3600 < t <= 7 * 24 * 3600 for t in ttls)


async def test_an_unknown_work_is_not_found(redis_client):
    with pytest.raises(WorkNotFound):
        await client(redis_client, FakeMusicBrainz()).work("00000000-0000-0000-0000-000000000000")


async def test_one_request_per_slot_across_clients(redis_client):
    """Two lookups (two processes, as far as Redis knows) never send
    requests closer together than the slot."""
    import asyncio

    stamps: list[float] = []
    fake = FakeMusicBrainz()

    def timed(request):
        stamps.append(time.monotonic())
        return fake(request)

    first = client(redis_client, timed, sleep=asyncio.sleep, slot_ms=SLOT_MS)
    second = client(redis_client, timed, sleep=asyncio.sleep, slot_ms=SLOT_MS)
    await asyncio.gather(
        first.search(Wanted("Moonlight Sonata", [])),
        second.search(Wanted("Sonata", [])),
    )
    assert len(stamps) == 2
    assert abs(stamps[1] - stamps[0]) >= 1.0


async def test_waiting_past_the_deadline_gives_up(redis_client):
    await redis_client.set(SLOT_KEY, b"1", px=5000)
    fake = FakeMusicBrainz()
    with pytest.raises(LookupUnavailable):
        await client(redis_client, fake, timeout=0.5).search(Wanted("Moonlight Sonata", []))
    assert fake.requests == []
