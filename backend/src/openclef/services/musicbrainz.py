"""Looking pieces up on MusicBrainz (openclef#42).

MusicBrainz asks for at most one request per second from an application,
and a User-Agent naming it. Every process shares one slot in Redis, so
the app's workers together stay under the limit. Answers are cached in
Redis (searches a day, works and artists a week); errors never are.

A lookup has one deadline for everything it does, waiting for slots
included. MusicBrainz answers "busy" now and then even well under the
limit: it is asked again, more slowly, until the deadline, then
`LookupUnavailable`, and the person types the details in themselves.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any

import httpx
import structlog
from redis.asyncio import Redis

from openclef.config import Settings
from openclef.services import work_match
from openclef.services.work_match import Ranked, Wanted

log = structlog.get_logger(__name__)

SEARCH_TTL = 24 * 3600
DETAIL_TTL = 7 * 24 * 3600
SLOT_KEY = "openclef:musicbrainz:slot"
CACHE_PREFIX = "openclef:musicbrainz:"
# A little over a second between requests, across every process.
SLOT_MS = 1100
RETRY_PAUSE = 1.0
MAX_ATTEMPTS = 8
# Artists this sure are taken as the composer the person meant.
ARTIST_SCORE = 90


class LookupUnavailable(Exception):
    """MusicBrainz couldn't be reached, was busy, or ran out of time."""


class WorkNotFound(Exception):
    """No work with that id."""


class MusicBrainz:
    def __init__(
        self,
        redis: Redis,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep=asyncio.sleep,
        clock=time.monotonic,
        slot_ms: int = SLOT_MS,
        timeout: float | None = None,
    ) -> None:
        self._redis = redis
        self._base = settings.musicbrainz_url.rstrip("/")
        self._timeout = timeout if timeout is not None else settings.lookup_timeout_seconds
        self._agent = f"OpenClef/{settings.version} ( https://github.com/mekstromjr/openclef )"
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._slot_ms = slot_ms

    # --- Public -----------------------------------------------------------

    async def search(self, wanted: Wanted, limit: int = 10) -> Ranked:
        """Candidate works for a piece, ranked, with `best` set when exactly
        one passes the strict check."""
        deadline = self._clock() + self._timeout
        async with self._client() as client:
            ids: list[str] = []
            if wanted.composers:
                ids = await self._artist_ids(client, wanted.composers[0], deadline)
            wanted = Wanted(
                wanted.title, wanted.composers, wanted.catalogue, wanted.arrangers, frozenset(ids)
            )
            words = work_match.lucene_escape(f"{wanted.title} {wanted.catalogue or ''}")
            if not words:
                return Ranked([], None)
            works: list[dict[str, Any]] = []
            if ids:
                query = f"work:({words}) AND arid:({' OR '.join(ids)})"
                works = await self._works(client, query, deadline)
            if not any(
                work_match.titles_agree(wanted.words, [c.title, *c.aliases])
                for c in map(work_match.candidate_from, works)
            ):
                # The composer isn't on MusicBrainz under that name, or
                # has no work by this title (your own arrangement): show
                # what the title alone finds.
                works = await self._works(
                    client, f"work:({work_match.lucene_escape(wanted.title)})", deadline
                )
        return work_match.rank(wanted, [work_match.candidate_from(w) for w in works], limit)

    async def work(self, work_id: str) -> dict[str, Any]:
        """A work's proposed fields and links (`work_match.proposal`)."""
        deadline = self._clock() + self._timeout
        async with self._client() as client:
            detail = await self._get(
                client,
                f"work/{work_id}",
                {"inc": "artist-rels url-rels aliases"},
                DETAIL_TTL,
                deadline,
            )
            latin: dict[str, str] = {}
            for artist_id in work_match.needs_latin_name(detail)[:3]:
                artist = await self._get(
                    client, f"artist/{artist_id}", {"inc": "aliases"}, DETAIL_TTL, deadline
                )
                if name := work_match.latin_name(artist):
                    latin[artist_id] = name
        return work_match.proposal(detail, latin)

    # --- Requests ---------------------------------------------------------

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base,
            headers={"User-Agent": self._agent, "Accept": "application/json"},
            transport=self._transport,
        )

    async def _artist_ids(self, client: httpx.AsyncClient, name: str, deadline: float) -> list[str]:
        words = work_match.lucene_escape(name)
        if not words:
            return []
        found = await self._get(
            client, "artist/", {"query": words, "limit": "5"}, SEARCH_TTL, deadline
        )
        return [
            a["id"]
            for a in found.get("artists") or []
            if int(a.get("score") or 0) >= ARTIST_SCORE
            and a.get("type") in (None, "Person")
            and work_match.artist_matches(name, a)
        ][:3]

    async def _works(
        self, client: httpx.AsyncClient, query: str, deadline: float
    ) -> list[dict[str, Any]]:
        found = await self._get(
            client, "work/", {"query": query, "limit": "25"}, SEARCH_TTL, deadline
        )
        return list(found.get("works") or [])

    async def _get(
        self,
        client: httpx.AsyncClient,
        path: str,
        params: dict[str, str],
        ttl: int,
        deadline: float,
    ) -> dict[str, Any]:
        params = {**params, "fmt": "json"}
        key = (
            CACHE_PREFIX
            + hashlib.sha256(json.dumps([path, sorted(params.items())]).encode()).hexdigest()
        )
        cached = await self._redis.get(key)
        if cached is not None:
            return json.loads(cached)

        # MusicBrainz answers "busy" now and then even well under its
        # limit: keep asking, a little slower each time, until the deadline.
        pause = RETRY_PAUSE
        for attempt in range(1, MAX_ATTEMPTS + 1):
            await self._take_slot(deadline)
            remaining = deadline - self._clock()
            try:
                response = await client.get(path, params=params, timeout=max(remaining, 0.5))
            except httpx.HTTPError as exc:
                log.warning("openclef.musicbrainz.unreachable", path=path, error=str(exc))
                response = None
            if response is not None and response.status_code == 404:
                raise WorkNotFound(path)
            if response is not None and response.status_code == 200:
                try:
                    body = response.json()
                except ValueError:
                    body = None
                if isinstance(body, dict) and "error" not in body:
                    await self._redis.set(key, json.dumps(body), ex=ttl)
                    return body
            if response is not None:
                log.info(
                    "openclef.musicbrainz.busy",
                    path=path,
                    status=response.status_code,
                    attempt=attempt,
                )
            if attempt < MAX_ATTEMPTS and self._clock() + pause < deadline:
                await self._sleep(pause)
                pause *= 1.5
                continue
            break
        raise LookupUnavailable(path)

    async def _take_slot(self, deadline: float) -> None:
        """Wait for this process's turn: one request per slot, app-wide."""
        while True:
            if await self._redis.set(SLOT_KEY, b"1", nx=True, px=self._slot_ms):
                return
            wait_ms = await self._redis.pttl(SLOT_KEY)
            wait = max(wait_ms, 50) / 1000 if wait_ms and wait_ms > 0 else 0.05
            if self._clock() + wait >= deadline:
                raise LookupUnavailable("no request slot before the deadline")
            await self._sleep(wait)
