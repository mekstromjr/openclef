"""Argon2id password hashing with per-install pepper.

The pepper is mixed in by appending to the password before hashing.
That keeps the hash format compatible with argon2-cffi's PHC string
(`$argon2id$...`) so we can rotate Argon2 cost params without
re-hashing — the library handles version/parameter detection on
verify automatically.

Pepper rotation, by contrast, requires re-hashing every password,
which is why the pepper lives in env (the operator decides when to
rotate) rather than in the DB.
"""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from openclef.config import get_settings


def _hasher() -> PasswordHasher:
    s = get_settings()
    return PasswordHasher(
        time_cost=s.argon2_time_cost,
        memory_cost=s.argon2_memory_cost,
        parallelism=s.argon2_parallelism,
    )


def _peppered(password: str) -> str:
    # Outside dev the settings refuse to load without a pepper (config.py);
    # in dev it may be empty.
    return password + (get_settings().pepper or "")


def hash_password(password: str) -> str:
    """Return an argon2id PHC string for the given plaintext password."""
    return _hasher().hash(_peppered(password))


def verify_password(password: str, hashed: str) -> bool:
    """Constant-time verify; returns False on mismatch, raises on malformed input."""
    try:
        _hasher().verify(hashed, _peppered(password))
        return True
    except VerifyMismatchError:
        return False


def needs_rehash(hashed: str) -> bool:
    """True when stored hash uses outdated cost params and should be rehashed on next login."""
    return _hasher().check_needs_rehash(hashed)


# A hash nobody's password matches, made with the current cost params, so
# checking a login against it costs the same as checking a real one.
_dummy_hashes: dict[tuple[int, int, int], str] = {}


def burn_verify(password: str) -> None:
    """Spend one Argon2 verification on nothing. Login calls this when the
    username is unknown or the account has no password, so the response
    takes as long as a wrong password and doesn't reveal which usernames
    exist (openclef#99)."""
    hasher = _hasher()
    params = (hasher.time_cost, hasher.memory_cost, hasher.parallelism)
    if params not in _dummy_hashes:
        _dummy_hashes[params] = hasher.hash(secrets.token_urlsafe(16))
    verify_password(password, _dummy_hashes[params])
