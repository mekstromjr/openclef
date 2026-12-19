"""Unit tests for openclef.auth.hashing.

Argon2 is intentionally slow, so these tests pin the cost params low
to keep the suite fast. Verifies pepper integration and mismatch
behavior. The rule that a pepper is required outside dev lives in the
settings (tests/test_config.py).
"""

from __future__ import annotations

import pytest

from openclef.auth import hashing
from openclef.auth.hashing import (
    burn_verify,
    hash_password,
    needs_rehash,
    verify_password,
)


@pytest.fixture(autouse=True)
def fast_argon2(monkeypatch):
    """Override argon2 cost params so the test suite stays under a second."""
    monkeypatch.setenv("OPENCLEF_ARGON2_TIME_COST", "1")
    monkeypatch.setenv("OPENCLEF_ARGON2_MEMORY_COST", "8192")
    monkeypatch.setenv("OPENCLEF_ARGON2_PARALLELISM", "1")
    monkeypatch.setenv("OPENCLEF_PEPPER", "test-pepper")
    monkeypatch.setenv("OPENCLEF_ENV", "dev")


def test_hash_then_verify_round_trip():
    h = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", h) is True


def test_verify_rejects_wrong_password():
    h = hash_password("correct horse battery staple")
    assert verify_password("wrong password", h) is False


def test_pepper_changes_hash(monkeypatch):
    h_with_pepper = hash_password("hello")
    monkeypatch.setenv("OPENCLEF_PEPPER", "different-pepper")
    # A hash made with one pepper should not verify under another.
    assert verify_password("hello", h_with_pepper) is False


def test_missing_pepper_allowed_in_dev(monkeypatch):
    monkeypatch.delenv("OPENCLEF_PEPPER", raising=False)
    monkeypatch.setenv("OPENCLEF_ENV", "dev")
    # No exception — dev allows the empty-pepper path
    h = hash_password("hello")
    assert verify_password("hello", h) is True


def test_needs_rehash_detects_old_params(monkeypatch):
    h = hash_password("hello")
    assert needs_rehash(h) is False
    # Bump cost above the hash's stored cost
    monkeypatch.setenv("OPENCLEF_ARGON2_TIME_COST", "5")
    assert needs_rehash(h) is True


def test_burn_verify_costs_one_real_verification(monkeypatch):
    # Login spends this on unknown usernames, so they take as long as a
    # wrong password (openclef#99). It must really run Argon2, against a
    # hash made with the current cost params, and accept nothing.
    calls = []
    real_verify = hashing.verify_password
    monkeypatch.setattr(
        hashing, "verify_password", lambda pw, h: calls.append(h) or real_verify(pw, h)
    )
    burn_verify("anything")
    burn_verify("anything")
    assert len(calls) == 2
    assert calls[0] == calls[1]  # made once, then reused
    assert calls[0].startswith("$argon2id$v=19$m=8192,t=1,p=1$")
