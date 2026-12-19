"""Migration up/down round-trip.

Verifies `alembic upgrade head` then `alembic downgrade base` leaves a
clean database (no leftover tables, no leftover enum types) — protects
against asymmetric upgrade/downgrade in future revisions.

Uses its OWN ephemeral container (independent of the session-scoped
test postgres) so the destructive downgrade can't poison other tests.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text

from tests.unavailable import unavailable

# DOCKER_HOST is patched in conftest._ensure_docker_host before this
# module imports testcontainers. Importing here is fine.
try:
    from testcontainers.postgres import PostgresContainer
except Exception:  # pragma: no cover
    PostgresContainer = None


_ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


@pytest.fixture(scope="module")
def fresh_database_url():
    """Sync URL of an empty database this module may destroy.

    In CI (OPENCLEF_TEST_DATABASE_URL set) a scratch database is created on
    the shared service Postgres and dropped afterwards; locally a dedicated
    container is started.
    """
    external_url = os.environ.get("OPENCLEF_TEST_DATABASE_URL")
    if external_url:
        server_url = make_url(external_url.replace("+asyncpg", ""))
        scratch_name = f"openclef_migration_{uuid.uuid4().hex[:8]}"
        admin_engine = create_engine(server_url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{scratch_name}"'))
        try:
            yield server_url.set(database=scratch_name).render_as_string(hide_password=False)
        finally:
            with admin_engine.connect() as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)'))
            admin_engine.dispose()
        return

    if PostgresContainer is None:
        unavailable("testcontainers not importable")
    try:
        container = PostgresContainer("postgres:16.6-alpine", driver="psycopg2")
        container.start()
    except Exception as exc:
        unavailable(f"Docker unavailable: {exc}")
    yield container.get_connection_url()
    container.stop()


def test_upgrade_then_downgrade_is_clean(fresh_database_url):
    sync_url = fresh_database_url
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", sync_url)

    command.upgrade(cfg, "head")

    eng = create_engine(sync_url)
    with eng.connect() as conn:
        # 19 tables expected (excluding alembic_version)
        rows = (
            conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname='public' AND tablename != 'alembic_version' "
                    "ORDER BY tablename"
                )
            )
            .scalars()
            .all()
        )
        assert sorted(rows) == [
            "annotation_revisions",
            "annotations",
            "arrangement_tags",
            "arrangements",
            "backup_runs",
            "enrichment_jobs",
            "group_members",
            "groups",
            "notifications",
            "part_flows",
            "parts",
            "setlist_items",
            "setlist_shares",
            "setlists",
            "share_requests",
            "storage_purges",
            "tags",
            "tracks",
            "user_settings",
            "users",
        ]
        # search_vector + GIN index are present
        sv_exists = conn.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name='arrangements' AND column_name='search_vector')"
            )
        ).scalar()
        assert sv_exists is True
        gin_exists = conn.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_indexes WHERE indexname='ix_arrangements_search_vector')"
            )
        ).scalar()
        assert gin_exists is True

    command.downgrade(cfg, "base")

    with eng.connect() as conn:
        # No domain tables should remain (alembic_version is left by alembic itself)
        rows = (
            conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname='public' AND tablename != 'alembic_version'"
                )
            )
            .scalars()
            .all()
        )
        assert rows == []
        # Enum types are dropped
        enums = (
            conn.execute(
                text(
                    "SELECT typname FROM pg_type "
                    "WHERE typname IN ('user_role','theme','key_signature','period','edition_type','part_type','enrichment_job_status','share_permission')"
                )
            )
            .scalars()
            .all()
        )
        assert enums == []


def test_sharing_migration_keeps_existing_rows(fresh_database_url):
    """0004 renames the owner column and credits existing setlist items to
    the setlist's owner, without touching the data."""
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", fresh_database_url)
    command.upgrade(cfg, "0003_complete_key_signatures")

    eng = create_engine(fresh_database_url)
    user_id, arrangement_id, setlist_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, username, role) VALUES (:id, 'owner', 'user')"),
            {"id": user_id},
        )
        conn.execute(
            text("INSERT INTO arrangements (id, title, created_by) VALUES (:id, 'Trio', :owner)"),
            {"id": arrangement_id, "owner": user_id},
        )
        conn.execute(
            text("INSERT INTO setlists (id, name, owner_id) VALUES (:id, 'Recital', :owner)"),
            {"id": setlist_id, "owner": user_id},
        )
        conn.execute(
            text(
                "INSERT INTO setlist_items (setlist_id, position, arrangement_id) VALUES (:s, 0, :a)"
            ),
            {"s": setlist_id, "a": arrangement_id},
        )

    command.upgrade(cfg, "head")
    with eng.connect() as conn:
        # 0010 renames it again: who added it, for reference (openclef#85).
        assert conn.execute(text("SELECT added_by FROM arrangements")).scalar_one() == user_id
        assert conn.execute(text("SELECT added_by FROM setlist_items")).scalar_one() == user_id

    command.downgrade(cfg, "0003_complete_key_signatures")
    with eng.connect() as conn:
        assert conn.execute(text("SELECT created_by FROM arrangements")).scalar_one() == user_id
    command.downgrade(cfg, "base")
    eng.dispose()


def test_entry_ids_migration_backfills_and_downgrades(fresh_database_url):
    """0005 gives existing entries ids; going back drops entries for deleted
    pieces and closes the gaps they leave in the running order."""
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", fresh_database_url)
    command.upgrade(cfg, "0004_sharing")

    eng = create_engine(fresh_database_url)
    user_id, arrangement_id, setlist_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, username, role) VALUES (:id, 'owner', 'user')"),
            {"id": user_id},
        )
        conn.execute(
            text("INSERT INTO arrangements (id, title, owner_id) VALUES (:id, 'Trio', :owner)"),
            {"id": arrangement_id, "owner": user_id},
        )
        conn.execute(
            text("INSERT INTO setlists (id, name, owner_id) VALUES (:id, 'Recital', :owner)"),
            {"id": setlist_id, "owner": user_id},
        )
        for position in range(3):
            conn.execute(
                text(
                    "INSERT INTO setlist_items (setlist_id, position, arrangement_id) VALUES (:s, :p, :a)"
                ),
                {"s": setlist_id, "p": position, "a": arrangement_id},
            )

    command.upgrade(cfg, "head")
    with eng.begin() as conn:
        ids = conn.execute(text("SELECT id FROM setlist_items")).scalars().all()
        assert len(set(ids)) == 3 and None not in ids
        # An entry needs a piece or a deletion record.
        failed = False
        try:
            with conn.begin_nested():
                conn.execute(
                    text("UPDATE setlist_items SET arrangement_id = NULL WHERE position = 1")
                )
        except Exception:
            failed = True
        assert failed
        conn.execute(
            text(
                "UPDATE setlist_items SET arrangement_id = NULL, title_snapshot = 'Trio', "
                "deleted_at = now() WHERE position = 1"
            )
        )

    command.downgrade(cfg, "0004_sharing")
    with eng.connect() as conn:
        positions = (
            conn.execute(text("SELECT position FROM setlist_items ORDER BY position"))
            .scalars()
            .all()
        )
        assert positions == [0, 1]
    command.downgrade(cfg, "base")
    eng.dispose()


def test_one_library_migration_keeps_pieces_when_their_adder_goes(fresh_database_url):
    """0010: the piece's owner becomes who added it, and deleting that
    account clears it instead of being refused. Going back gives such rows
    the oldest account."""
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", fresh_database_url)
    command.upgrade(cfg, "0009_share_people_requests")

    eng = create_engine(fresh_database_url)
    keeper, leaver, arrangement_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, username, role, created_at) VALUES (:id, 'keeper', 'user', now() - interval '1 day')"
            ),
            {"id": keeper},
        )
        conn.execute(
            text("INSERT INTO users (id, username, role) VALUES (:id, 'leaver', 'user')"),
            {"id": leaver},
        )
        conn.execute(
            text("INSERT INTO arrangements (id, title, owner_id) VALUES (:id, 'Trio', :owner)"),
            {"id": arrangement_id, "owner": leaver},
        )
        conn.execute(
            text(
                "INSERT INTO parts (id, arrangement_id, part_type, label, page_count, file_size_bytes, "
                "storage_key, uploaded_by) VALUES (:id, :a, 'Full Score', 'Full Score', 1, 1, 'k', :u)"
            ),
            {"id": uuid.uuid4(), "a": arrangement_id, "u": leaver},
        )
        conn.execute(
            text("INSERT INTO partnerships (sharer_id, partner_id) VALUES (:a, :b)"),
            {"a": leaver, "b": keeper},
        )

    command.upgrade(cfg, "head")
    with eng.begin() as conn:
        assert conn.execute(text("SELECT added_by FROM arrangements")).scalar_one() == leaver
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": leaver})
        assert conn.execute(text("SELECT added_by FROM arrangements")).scalar_one() is None
        assert conn.execute(text("SELECT uploaded_by FROM parts")).scalar_one() is None

    command.downgrade(cfg, "0009_share_people_requests")
    with eng.connect() as conn:
        assert conn.execute(text("SELECT owner_id FROM arrangements")).scalar_one() == keeper
        assert conn.execute(text("SELECT uploaded_by FROM parts")).scalar_one() == keeper
        # The dropped table comes back empty.
        assert conn.execute(text("SELECT count(*) FROM partnerships")).scalar_one() == 0
    command.downgrade(cfg, "base")
    eng.dispose()


def test_recently_deleted_migration_downgrades_without_bringing_things_back(fresh_database_url):
    """0017: going back to 0016 can't show a deleted mark, so deleted parts
    and setlists go, and the parts' files join the old purge list."""
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", fresh_database_url)
    command.upgrade(cfg, "head")

    eng = create_engine(fresh_database_url)
    user, piece, kept, gone = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, username, role) VALUES (:id, 'u', 'user')"), {"id": user}
        )
        conn.execute(
            text("INSERT INTO arrangements (id, title) VALUES (:id, 'Trio')"), {"id": piece}
        )
        for part, deleted in ((kept, None), (gone, "now()")):
            conn.execute(
                text(
                    "INSERT INTO parts (id, arrangement_id, part_type, label, page_count, file_size_bytes, "
                    f"storage_key, display_storage_key, deleted_at) VALUES (:id, :a, 'Full Score', 'x', 1, 1, "
                    f":k, :d, {deleted or 'NULL'})"
                ),
                {"id": part, "a": piece, "k": f"uploads/{part}.pdf", "d": f"display/{part}.pdf"},
            )
        conn.execute(
            text("INSERT INTO setlists (id, name, owner_id) VALUES (:id, 'Live', :o)"),
            {"id": uuid.uuid4(), "o": user},
        )
        conn.execute(
            text(
                "INSERT INTO setlists (id, name, owner_id, deleted_at) VALUES (:id, 'Gone', :o, now())"
            ),
            {"id": uuid.uuid4(), "o": user},
        )

    command.downgrade(cfg, "0016_lookup_suggestions")
    with eng.connect() as conn:
        assert conn.execute(text("SELECT id FROM parts")).scalars().all() == [kept]
        assert conn.execute(text("SELECT name FROM setlists")).scalars().all() == ["Live"]
        keys = set(conn.execute(text("SELECT key FROM storage_purges")).scalars())
        assert keys == {f"uploads/{gone}.pdf", f"display/{gone}.pdf"}
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    eng.dispose()


def test_practice_tracks_migration_hands_track_files_to_the_purge_list(fresh_database_url):
    """0018: the previous release has no tracks, so going back drops them
    and their files join its purge list instead of being left behind."""
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", fresh_database_url)
    command.upgrade(cfg, "head")

    eng = create_engine(fresh_database_url)
    piece, part = uuid.uuid4(), uuid.uuid4()
    keys = [f"tracks/{piece}/{uuid.uuid4()}.mp3", f"tracks/{piece}/{uuid.uuid4()}.mid"]
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO arrangements (id, title) VALUES (:id, 'Trio')"), {"id": piece}
        )
        conn.execute(
            text(
                "INSERT INTO parts (id, arrangement_id, part_type, label, page_count, file_size_bytes, storage_key) "
                "VALUES (:id, :a, 'Part', 'Cello', 1, 1, 'scores/x.pdf')"
            ),
            {"id": part, "a": piece},
        )
        for key, pinned, deleted in ((keys[0], None, "NULL"), (keys[1], part, "now()")):
            conn.execute(
                text(
                    "INSERT INTO tracks (id, arrangement_id, part_id, label, format, file_size_bytes, "
                    f"file_hash_sha256, storage_key, deleted_at) VALUES (:id, :a, :p, 'x', 'mp3', 1, 'h', :k, {deleted})"
                ),
                {"id": uuid.uuid4(), "a": piece, "p": pinned, "k": key},
            )
        # Formats outside the list are refused by the database too.
        with pytest.raises(Exception, match="ck_tracks_format"), conn.begin_nested():
            conn.execute(
                text(
                    "INSERT INTO tracks (id, arrangement_id, label, format, file_size_bytes, file_hash_sha256, "
                    "storage_key) VALUES (:id, :a, 'x', 'pdf', 1, 'h', 'k')"
                ),
                {"id": uuid.uuid4(), "a": piece},
            )

    command.downgrade(cfg, "0017_recently_deleted")
    with eng.connect() as conn:
        assert not conn.execute(text("SELECT to_regclass('public.tracks')")).scalar()
        assert set(conn.execute(text("SELECT key FROM storage_purges")).scalars()) == set(keys)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    eng.dispose()
