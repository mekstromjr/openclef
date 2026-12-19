"""Accounts and their settings."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field

from openclef.models.enums import Theme, UserRole
from openclef.schemas._base import _LAX, _READ_CONFIG, _WRITE_CONFIG

# --- User -------------------------------------------------------------


class UserRead(BaseModel):
    model_config = _READ_CONFIG

    id: uuid.UUID
    username: str
    email: str | None
    role: UserRole
    created_at: datetime
    updated_at: datetime
    # The SSO subject itself stays server-side; the UI only needs to know.
    sso_linked: bool = False
    has_password: bool = True


class UserCreate(BaseModel):
    model_config = _WRITE_CONFIG

    username: str = Field(min_length=1, max_length=64)
    email: str | None = None
    password_hash: str | None = None  # populated by auth code, not API clients
    oidc_sub: str | None = None
    role: Annotated[UserRole, _LAX] = UserRole.USER


class UserUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    email: str | None = None
    role: Annotated[UserRole, _LAX] | None = None


# --- UserSettings -----------------------------------------------------


class UserSettingsRead(BaseModel):
    model_config = _READ_CONFIG

    user_id: uuid.UUID
    theme: Theme
    enrichment_default_enabled: bool
    enrichment_providers_jsonb: list[dict[str, Any]]
    preferences_jsonb: dict[str, Any]


class UserSettingsUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    theme: Annotated[Theme, _LAX] | None = None
    enrichment_default_enabled: bool | None = None
    enrichment_providers_jsonb: list[dict[str, Any]] | None = None
    preferences_jsonb: dict[str, Any] | None = None
