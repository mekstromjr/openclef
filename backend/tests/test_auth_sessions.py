"""Tests for openclef.auth.sessions.

Hits real Redis via the redis_client fixture for revocation tests.
Sign/parse tests are pure-Python and don't need Redis.
"""

from __future__ import annotations

import uuid

import pytest

from openclef.auth import sessions
from openclef.auth.sessions import (
    is_revoked,
    issue_session,
    parse_session,
    resolve_session,
    revoke,
)


@pytest.fixture(autouse=True)
def signing_env(monkeypatch):
    monkeypatch.setenv("OPENCLEF_SECRET_KEY", "test-secret-do-not-use-in-prod")
    monkeypatch.setenv("OPENCLEF_ENV", "dev")
    monkeypatch.setenv("OPENCLEF_SESSION_MAX_AGE_DAYS", "30")


def test_issue_then_parse_round_trip():
    user_id = uuid.uuid4()
    cookie, payload = issue_session(user_id)
    parsed = parse_session(cookie)
    assert parsed is not None
    assert parsed.user_id == user_id
    assert parsed.session_id == payload.session_id


def test_parse_rejects_tampered_cookie():
    _, _ = issue_session(uuid.uuid4())
    parsed = parse_session("totally-not-a-valid-cookie")
    assert parsed is None


def test_parse_rejects_wrong_signing_key(monkeypatch):
    cookie, _ = issue_session(uuid.uuid4())
    monkeypatch.setenv("OPENCLEF_SECRET_KEY", "different-secret")
    assert parse_session(cookie) is None


def test_missing_secret_key_allowed_in_dev(monkeypatch):
    monkeypatch.delenv("OPENCLEF_SECRET_KEY", raising=False)
    monkeypatch.setenv("OPENCLEF_ENV", "dev")
    cookie, payload = issue_session(uuid.uuid4())
    parsed = parse_session(cookie)
    assert parsed is not None
    assert parsed.session_id == payload.session_id


async def test_revocation_round_trip(redis_client):
    _, payload = issue_session(uuid.uuid4())
    assert await is_revoked(redis_client, payload.session_id) is False
    await revoke(redis_client, payload.session_id)
    assert await is_revoked(redis_client, payload.session_id) is True


async def test_revocation_ttl_set(redis_client):
    _, payload = issue_session(uuid.uuid4())
    await revoke(redis_client, payload.session_id)
    ttl = await redis_client.ttl(f"revoked:{payload.session_id}")
    # 30-day TTL in seconds = 2_592_000
    assert ttl > 2_500_000
    assert ttl <= 2_592_000


def test_dev_without_a_key_signs_with_a_random_one(monkeypatch):
    # Never a constant from the (public) source: each process makes its
    # own key, so a cookie from another process or a restart is refused.
    monkeypatch.delenv("OPENCLEF_SECRET_KEY", raising=False)
    monkeypatch.setattr(sessions, "_dev_key", None)
    cookie, _ = issue_session(uuid.uuid4())
    assert parse_session(cookie) is not None
    first = sessions.signing_key()
    monkeypatch.setattr(sessions, "_dev_key", None)  # a restart
    assert sessions.signing_key() != first
    assert parse_session(cookie) is None


async def test_resolve_session_accepts_a_live_cookie(redis_client):
    cookie, payload = issue_session(uuid.uuid4())
    resolved = await resolve_session(redis_client, cookie)
    assert resolved is not None and resolved.session_id == payload.session_id


async def test_resolve_session_refuses_a_logged_out_cookie(redis_client):
    cookie, payload = issue_session(uuid.uuid4())
    await revoke(redis_client, payload.session_id)
    assert parse_session(cookie) is not None  # still signed...
    assert await resolve_session(redis_client, cookie) is None  # ...but not live


async def test_resolve_session_refuses_no_cookie_or_a_bad_one(redis_client):
    assert await resolve_session(redis_client, None) is None
    assert await resolve_session(redis_client, "") is None
    assert await resolve_session(redis_client, "not-a-cookie") is None
