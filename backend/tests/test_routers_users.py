"""End-to-end tests for /api/v1/users (admin CRUD + /me/settings)."""

from __future__ import annotations

from openclef.auth.hashing import hash_password
from openclef.models.enums import UserRole
from openclef.models.user import User


async def _seed_user(session, *, username, password="hunter2hunter2", role=UserRole.USER):
    user = User(
        username=username,
        password_hash=hash_password(password),
        role=role,
    )
    session.add(user)
    await session.commit()
    return user


async def _login(client, username, password="hunter2hunter2"):
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text


# --- Admin guard -----------------------------------------------------


async def test_list_users_requires_admin(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="alice", role=UserRole.USER)
    await _login(app_kit.client, "alice")
    r = await app_kit.client.get("/api/v1/users")
    assert r.status_code == 403


async def test_list_users_as_admin(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
        await _seed_user(s, username="alice")
    await _login(app_kit.client, "boss")
    r = await app_kit.client.get("/api/v1/users")
    assert r.status_code == 200
    usernames = sorted(u["username"] for u in r.json())
    assert usernames == ["alice", "boss"]


# --- Create user ------------------------------------------------------


async def test_admin_creates_user(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.post(
        "/api/v1/users",
        json={
            "username": "newbie",
            "password_hash": "freshpassword",  # plaintext; route hashes
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "newbie"

    # And the new user can actually log in with that password
    r2 = await app_kit.client.post(
        "/api/v1/auth/login",
        json={"username": "newbie", "password": "freshpassword"},
    )
    assert r2.status_code == 200


async def test_create_rejects_duplicate_username(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    await app_kit.client.post(
        "/api/v1/users",
        json={"username": "twin", "password_hash": "hunter2hunter2"},
    )
    r = await app_kit.client.post(
        "/api/v1/users",
        json={"username": "twin", "password_hash": "hunter2hunter2"},
    )
    assert r.status_code == 409


async def test_create_rejects_reserved_username(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.post(
        "/api/v1/users",
        json={"username": "__deleted__", "password_hash": "hunter2hunter2"},
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "reserved_username"


# --- Patch user -------------------------------------------------------


async def test_admin_can_promote_user(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
        target = await _seed_user(s, username="alice")
    await _login(app_kit.client, "boss")
    r = await app_kit.client.patch(
        f"/api/v1/users/{target.id}",
        json={"role": "admin"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "admin"


# --- Demotion guards (openclef#99) ------------------------------------


async def test_admin_can_demote_another_admin(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
        other = await _seed_user(s, username="deputy", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.patch(f"/api/v1/users/{other.id}", json={"role": "user"})
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "user"


async def test_admin_cannot_demote_self(app_kit):
    # Even with another admin around: same rule as deleting yourself.
    async with app_kit.sessionmaker() as s:
        boss = await _seed_user(s, username="boss", role=UserRole.ADMIN)
        await _seed_user(s, username="deputy", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.patch(f"/api/v1/users/{boss.id}", json={"role": "user"})
    assert r.status_code == 409
    assert r.json()["detail"] == "cannot_demote_self"


async def test_the_break_glass_account_cannot_be_demoted(app_kit, monkeypatch):
    monkeypatch.setenv("OPENCLEF_ADMIN_USER", "clefadmin")
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
        glass = await _seed_user(s, username="clefadmin", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.patch(f"/api/v1/users/{glass.id}", json={"role": "user"})
    assert r.status_code == 409
    assert r.json()["detail"] == "cannot_demote_break_glass"


async def test_setting_the_same_role_is_not_a_demotion(app_kit):
    async with app_kit.sessionmaker() as s:
        boss = await _seed_user(s, username="boss", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.patch(
        f"/api/v1/users/{boss.id}", json={"role": "admin", "email": "boss@example.test"}
    )
    assert r.status_code == 200, r.text


async def _wait_until_blocked_on_a_lock(sessionmaker, timeout=10.0):
    """Wait until some other connection is waiting for a row lock."""
    import asyncio

    from sqlalchemy import text

    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        async with sessionmaker() as s:
            waiting = (
                await s.execute(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
                    )
                )
            ).scalar_one()
        if waiting:
            return
        assert asyncio.get_running_loop().time() < deadline, "request never waited for the lock"
        await asyncio.sleep(0.05)


async def test_two_admins_demoting_each_other_leave_one(app_kit):
    """Each demotion alone passes the checks. Anna's is held half done (her
    transaction has locked the admin rows and demoted Ben, not committed);
    Ben's request to demote Anna must wait for that lock, then see that he
    is no longer an admin. Without the lock both would succeed and leave
    the install with no admin."""
    import asyncio

    from sqlalchemy import func, select, update

    async with app_kit.sessionmaker() as s:
        anna = await _seed_user(s, username="anna", role=UserRole.ADMIN)
        ben = await _seed_user(s, username="ben", role=UserRole.ADMIN)
    await _login(app_kit.client, "ben")

    async with app_kit.sessionmaker() as anna_txn:
        await anna_txn.execute(select(User.id).where(User.role == UserRole.ADMIN).with_for_update())
        await anna_txn.execute(update(User).where(User.id == ben.id).values(role=UserRole.USER))

        ben_request = asyncio.create_task(
            app_kit.client.patch(f"/api/v1/users/{anna.id}", json={"role": "user"})
        )
        await _wait_until_blocked_on_a_lock(app_kit.sessionmaker)
        assert not ben_request.done()
        await anna_txn.commit()

    r = await ben_request
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "admin_required"
    async with app_kit.sessionmaker() as s:
        admins = (
            await s.execute(select(func.count()).where(User.role == UserRole.ADMIN))
        ).scalar_one()
    assert admins == 1


# --- Delete + anonymize ----------------------------------------------


async def test_delete_user_removes_the_account(app_kit):
    """What's kept and what goes is tests/test_account_deletion.py."""
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
        alice = await _seed_user(s, username="alice")

    await _login(app_kit.client, "boss")
    r = await app_kit.client.delete(f"/api/v1/users/{alice.id}")
    assert r.status_code == 204

    async with app_kit.sessionmaker() as s:
        from sqlalchemy import select

        gone = (await s.execute(select(User).where(User.id == alice.id))).scalar_one_or_none()
        assert gone is None


async def test_admin_cannot_delete_self(app_kit):
    async with app_kit.sessionmaker() as s:
        boss = await _seed_user(s, username="boss", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.delete(f"/api/v1/users/{boss.id}")
    assert r.status_code == 409
    assert r.json()["detail"] == "cannot_delete_self"


async def test_two_admins_deleting_each_other_leave_one(app_kit):
    """As with demotion: Anna's delete of Ben is held half done; Ben's
    delete of Anna waits for the admin rows, then finds he is gone."""
    import asyncio

    from sqlalchemy import delete, func, select

    async with app_kit.sessionmaker() as s:
        anna = await _seed_user(s, username="anna", role=UserRole.ADMIN)
        ben = await _seed_user(s, username="ben", role=UserRole.ADMIN)
    await _login(app_kit.client, "ben")

    async with app_kit.sessionmaker() as anna_txn:
        await anna_txn.execute(
            select(User.id).where(User.role == UserRole.ADMIN).order_by(User.id).with_for_update()
        )
        await anna_txn.execute(delete(User).where(User.id == ben.id))

        ben_request = asyncio.create_task(app_kit.client.delete(f"/api/v1/users/{anna.id}"))
        await _wait_until_blocked_on_a_lock(app_kit.sessionmaker)
        assert not ben_request.done()
        await anna_txn.commit()

    r = await ben_request
    assert r.status_code == 403, r.text
    async with app_kit.sessionmaker() as s:
        admins = (
            await s.execute(select(func.count()).where(User.role == UserRole.ADMIN))
        ).scalar_one()
    assert admins == 1


async def test_deleting_an_admin_lets_their_setlist_save_finish(app_kit):
    """The admin lock must not block foreign-key checks. Ben's setlist save
    holds his setlist; Anna's delete of Ben takes the admin rows and waits
    for that setlist; the save then inserts an entry naming Ben, whose
    foreign-key check needs KEY SHARE on his row. With FOR UPDATE on the
    admin rows that is a deadlock; with NO KEY UPDATE both finish."""
    import asyncio

    from sqlalchemy import select, text

    from openclef.models.setlist import Setlist

    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="anna", role=UserRole.ADMIN)
        ben = await _seed_user(s, username="ben", role=UserRole.ADMIN)
        setlist = Setlist(owner_id=ben.id, name="Ben's recital")
        s.add(setlist)
        await s.commit()
    await _login(app_kit.client, "anna")

    async with app_kit.sessionmaker() as bens_save:
        await bens_save.execute(
            select(Setlist.id).where(Setlist.id == setlist.id).with_for_update()
        )
        delete_ben = asyncio.create_task(app_kit.client.delete(f"/api/v1/users/{ben.id}"))
        await _wait_until_blocked_on_a_lock(app_kit.sessionmaker)
        # What the save's insert does to check `added_by`: blocks forever
        # (a deadlock) if the delete holds Ben's row FOR UPDATE.
        await asyncio.wait_for(
            bens_save.execute(
                text("SELECT id FROM users WHERE id = :id FOR KEY SHARE"), {"id": ben.id}
            ),
            timeout=5,
        )
        await bens_save.commit()

    r = await delete_ben
    assert r.status_code == 204, r.text


async def test_delete_invalid_uuid(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="boss", role=UserRole.ADMIN)
    await _login(app_kit.client, "boss")
    r = await app_kit.client.delete("/api/v1/users/not-a-uuid")
    assert r.status_code == 422


# --- /me/settings ----------------------------------------------------


async def test_get_settings_autocreates(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="alice")
    await _login(app_kit.client, "alice")
    r = await app_kit.client.get("/api/v1/users/me/settings")
    assert r.status_code == 200
    body = r.json()
    assert body["theme"] == "system"
    assert body["enrichment_default_enabled"] is False


async def test_patch_settings_round_trip(app_kit):
    async with app_kit.sessionmaker() as s:
        await _seed_user(s, username="alice")
    await _login(app_kit.client, "alice")
    r = await app_kit.client.patch(
        "/api/v1/users/me/settings",
        json={"theme": "dark", "enrichment_default_enabled": True},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["theme"] == "dark"
    assert body["enrichment_default_enabled"] is True

    # Confirm persisted
    r2 = await app_kit.client.get("/api/v1/users/me/settings")
    assert r2.json()["theme"] == "dark"


async def test_settings_requires_session(app_kit):
    r = await app_kit.client.get("/api/v1/users/me/settings")
    assert r.status_code == 401
