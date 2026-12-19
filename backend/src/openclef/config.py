from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPENCLEF_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Identity
    app_name: str = "openclef"
    version: str = Field(default="dev", description="Build SHA or semver tag (set by CI)")
    env: Literal["dev", "staging", "prod"] = "dev"

    # Database
    database_url: str = "postgresql+asyncpg://openclef:openclef@localhost:5432/openclef"
    auto_migrate: bool = True

    # Storage backend: a local directory or an S3-compatible bucket.
    storage_backend: Literal["local", "s3"] = "local"
    data_dir: Path = Path("/var/lib/openclef/data")
    # S3 / S3-compatible (Garage, MinIO, B2, R2). Required when
    # storage_backend == "s3". `s3_endpoint` empty = use AWS;
    # `s3_path_style=True` is needed for Garage and most non-AWS S3.
    s3_bucket: str | None = None
    s3_endpoint: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_path_style: bool = False
    # Thumbnail FS LRU cache (s3 backend only — no-op for local).
    thumbnail_cache_mb: int = 500

    # --- Uploads + thumbnails ---
    # Hard cap per uploaded PDF. Checked against Content-Length before the
    # body is read, then again on the actual byte count.
    max_upload_mb: int = 100
    upload_chunk_bytes: int = 1024 * 1024
    # Width of the first-page thumbnail PNG the worker renders.
    thumbnail_width_px: int = 600
    # Images in a PDF sharper than this (by a factor of 2 or more) are
    # brought down to about it in the copy the viewer gets (openclef#87).
    # 300 dpi is print resolution: past any tablet screen at full page.
    display_max_dpi: int = 300
    # Fax-encoded images larger than this are left for the viewer as they
    # are: decoding takes ~1.44 bytes a pixel, and 400 MP (~580 MB) is what
    # a 1 GiB worker holds with room for its own ~250 MB. The Messiah's
    # 1200 dpi pages are 136 MP.
    display_max_image_pixels: int = 400_000_000
    # --- Recoverable deletes and housekeeping (openclef#45) ---
    # A deleted piece, and the files of a removed part, stay recoverable
    # this long before the worker erases them.
    deleted_retention_days: int = 30
    # How often the worker's housekeeping loop wakes (purges, backups).
    housekeeping_interval_seconds: int = 600
    # Backups: after the library changes, the worker writes one archive
    # (database dump + list of stored files) at most this often, into
    # storage under `backups/`, and keeps each this long.
    backup_enabled: bool = True
    backup_interval_hours: int = 6
    backup_retention_days: int = 30
    # pg_dump from the client package matching the server's major version
    # (the image ships postgresql-client-16).
    pg_dump_path: str = "pg_dump"
    # Restoring a backup into an empty install (openclef#45).
    pg_restore_path: str = "pg_restore"
    psql_path: str = "psql"
    backup_dump_timeout_seconds: int = 1800

    # Looking pieces up on MusicBrainz (openclef#42). One deadline covers a
    # whole lookup, waiting for the shared one-per-second slot included.
    musicbrainz_url: str = "https://musicbrainz.org/ws/2"
    lookup_timeout_seconds: float = 12.0
    # The worker's lookups after a multi-file upload: nobody is waiting, so
    # a busy MusicBrainz gets longer, and a job is tried this many times
    # (minutes apart) before it is marked failed.
    background_lookup_timeout_seconds: float = 90.0
    background_lookup_attempts: int = 6
    # Dramatiq broker. "stub" keeps jobs in memory (tests only).
    worker_broker: Literal["redis", "stub"] = "redis"

    # Redis: the Dramatiq broker, the session revocation set, login
    # rate-limit buckets and the MusicBrainz request slot and cache.
    redis_url: str = "redis://localhost:6379/0"

    # --- Auth ---
    # Cookie signing key. Required outside dev (see _require_secrets). Unset
    # in dev, each process makes a random one, so sessions end on restart.
    secret_key: str | None = None
    # Per-install pepper appended to passwords before Argon2 hashing.
    # Required outside dev; may be empty in dev.
    pepper: str | None = None
    # Argon2 cost params — defaults matched to argon2-cffi's hardened defaults.
    # Operators can override on weaker hardware via env.
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536  # 64 MiB
    argon2_parallelism: int = 4
    # Session lifetime, fixed from sign-in (not extended by use).
    session_max_age_days: int = 30
    # Login rate limit per username: 5 attempts, one more every 3 minutes.
    login_rate_limit_max: int = 5
    login_rate_limit_refill_seconds: int = 180
    # First-run admin bootstrap (optional). When BOTH are set, the
    # lifespan creates an admin silently if no users exist yet.
    admin_user: str | None = None
    admin_password: str | None = None

    # --- Optional OIDC sign-in (any standards-compliant provider) ---
    # All three of issuer, client id and client secret enable it; without
    # them the SSO routes 404 and only native accounts exist.
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    # Exact callback URL registered with the provider, e.g.
    # https://openclef.example.com/api/v1/auth/oidc/callback. Explicit
    # rather than derived, because behind a proxy the app can't be sure
    # of its own public scheme and host.
    oidc_redirect_uri: str | None = None
    # Button label on the login page ("Sign in with <name>").
    oidc_provider_name: str = "SSO"
    # Members of this group (from the `groups` claim) become admins.
    oidc_admin_group: str | None = None
    oidc_scopes: str = "openid profile email"

    @model_validator(mode="after")
    def _require_secrets(self) -> "Settings":
        """Outside dev, refuse to start without the signing key and the
        pepper, rather than failing at the first login (openclef#99)."""
        if self.env != "dev":
            missing = [
                f"OPENCLEF_{name.upper()}"
                for name in ("secret_key", "pepper")
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(
                    f"{' and '.join(missing)} must be set when OPENCLEF_ENV is {self.env!r}"
                )
        return self

    @property
    def oidc_enabled(self) -> bool:
        return bool(
            self.oidc_issuer
            and self.oidc_client_id
            and self.oidc_client_secret
            and self.oidc_redirect_uri
        )


def get_settings() -> Settings:
    return Settings()
