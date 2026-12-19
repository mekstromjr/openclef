"""Settings refuse to load outside dev without the auth secrets (openclef#99)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from openclef.config import Settings


@pytest.mark.parametrize("env", ["prod", "staging"])
def test_outside_dev_both_secrets_are_required(env):
    with pytest.raises(ValidationError, match="OPENCLEF_SECRET_KEY and OPENCLEF_PEPPER"):
        Settings(env=env, secret_key=None, pepper=None, _env_file=None)


def test_outside_dev_a_missing_signing_key_is_named(monkeypatch):
    monkeypatch.delenv("OPENCLEF_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError, match="OPENCLEF_SECRET_KEY must be set"):
        Settings(env="prod", pepper="p", _env_file=None)


def test_outside_dev_a_missing_pepper_is_named(monkeypatch):
    monkeypatch.delenv("OPENCLEF_PEPPER", raising=False)
    with pytest.raises(ValidationError, match="OPENCLEF_PEPPER must be set"):
        Settings(env="prod", secret_key="k", _env_file=None)


def test_outside_dev_with_both_secrets_loads():
    assert Settings(env="prod", secret_key="k", pepper="p", _env_file=None).env == "prod"


def test_dev_needs_neither(monkeypatch):
    monkeypatch.delenv("OPENCLEF_SECRET_KEY", raising=False)
    monkeypatch.delenv("OPENCLEF_PEPPER", raising=False)
    assert Settings(env="dev", _env_file=None).secret_key is None
