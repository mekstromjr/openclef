"""Signing in and first-run setup."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    model_config = {"extra": "forbid"}
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1)


class SetupRequest(BaseModel):
    model_config = {"extra": "forbid"}
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8)
    email: str | None = None
