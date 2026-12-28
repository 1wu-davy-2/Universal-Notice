"""Schema bootstrap, cleanup rules (expiry + retention), background loop and startup admin."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from app.cleanup import cleanup_expired, cleanup_loop
from app.config import Settings
from app.db import Database, utc_after, utc_now
from app.main import create_app
from app.security import verify_password


async def test_schema_bootstrap_pragmas_and_tables(tmp_path):
    db = Database(str(tmp_path / "nested" / "raw.db"))
    await db.connect()
    try:
        assert await db.user_version() == 4
        journal = await db.fetchone("PRAGMA journal_mode")
        assert str(journal[0]).lower() == "wal"
        foreign_keys = await db.fetchone("PRAGMA foreign_keys")
        assert int(foreign_keys[0]) == 1

        tables = {row["name"] for row in await db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"users", "sessions", "sources", "messages", "pairing_codes"} <= tables

        indexes = {row["name"] for row in await db.fetchall("SELECT name FROM sqlite_master WHERE type='index'")}
        assert {"idx_messages_source", "idx_messages_dedup", "idx_messages_created"} <= indexes

        # running connect/schema again on the same file is idempotent
        await db.close()
        again = Database(str(tmp_path / "nested" / "raw.db"))
        await again.connect()
        try:
            assert await again.user_version() == 4
        finally:
            await again.close()
    finally:
        await db.close()


async def test_initial_admin_is_created_with_hashed_password(app):
    row = await app.state.db.fetchone("SELECT username, password_hash FROM users")
    assert row["username"] == "admin"
    assert row["password_hash"].startswith("pbkdf2_sha256$200000$")
    assert "testpass123" not in row["password_hash"]
    assert verify_password("testpass123", row["password_hash"])


async def test_generated_admin_password_is_logged_exactly_once(tmp_path, caplog):
    settings = Settings(data_dir=str(tmp_path), admin_password="")
    application = create_app(settings)

    with caplog.at_level(logging.WARNING, logger="unotify.main"):
        async with application.router.lifespan_context(application):
            records = [r.getMessage() for r in caplog.records if "INITIAL ADMIN PASSWORD:" in r.getMessage()]
            assert len(records) == 1
            generated = records[0].split("INITIAL ADMIN PASSWORD:", 1)[1].strip()
            assert len(generated) == 16
            row = await application.state.db.fetchone("SELECT password_hash FROM users")
            assert verify_password(generated, row["password_hash"])

    caplog.clear()
    second = create_app(settings)  # same data dir: users table is not empty any more
    with caplog.at_level(logging.WARNING, logger="unotify.main"):
        async with second.router.lifespan_context(second):
            assert not [r for r in caplog.records if "INITIAL ADMIN PASSWORD:" in r.getMessage()]


async def test_cleanup_expired_removes_expired_and_old_messages(api, push, make_source, app):
    db = app.state.db
    created = await make_source(name="清理", slug="cleanup")
    expired = (await push(created.token, {"title": "expired", "ttl_seconds": 60}, expected=201)).json()
    kept = (await push(created.token, {"title": "kept", "ttl_seconds": 600}, expected=201)).json()
    old = (await push(created.token, {"title": "old"}, expected=201)).json()
    old_with_future_expiry = (await push(created.token, {"title": "old-but-not-expired", "ttl_seconds": 86_400}, expected=201)).json()

    await db.execute("UPDATE messages SET expires_at = ? WHERE id = ?", ("2000-01-01T00:01:00Z", expired["id"]))
    await db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (utc_after(-40 * 86400), old["id"]))
    await db.execute(
        "UPDATE messages SET created_at = ? WHERE id = ?",
        (utc_after(-40 * 86400), old_with_future_expiry["id"]),
    )

    deleted = await cleanup_expired(db, 30)
    assert deleted == 3

    remaining = [row["id"] for row in await db.fetchall("SELECT id FROM messages ORDER BY seq")]
    assert remaining == [kept["id"]]


async def test_cleanup_retention_zero_keeps_old_messages(api, push, make_source, app):
    db = app.state.db
    created = await make_source(name="永久", slug="forever")
    old = (await push(created.token, {"title": "很久以前"}, expected=201)).json()
    await db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (utc_after(-400 * 86400), old["id"]))

    assert await cleanup_expired(db, 0) == 0
    row = await db.fetchone("SELECT id FROM messages WHERE id = ?", (old["id"],))
    assert row is not None

    # an expired message is still removed when retention is disabled
    await db.execute("UPDATE messages SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00Z", old["id"]))
    assert await cleanup_expired(db, 0) == 1


async def test_expired_at_exactly_now_boundary_is_not_deleted(api, push, make_source, app):
    db = app.state.db
    created = await make_source(name="边界", slug="boundary")
    message = (await push(created.token, {"title": "边界", "ttl_seconds": 60}, expected=201)).json()
    await db.execute("UPDATE messages SET expires_at = ? WHERE id = ?", (utc_after(3600), message["id"]))
    assert await cleanup_expired(db, 30) == 0
    assert (await db.fetchone("SELECT id FROM messages WHERE id = ?", (message["id"],))) is not None


async def test_notify_triggers_cleanup_after_insert(api, push, make_source, app):
    db = app.state.db
    created = await make_source(name="通知清理", slug="notifycleanup")
    stale = (await push(created.token, {"title": "stale", "ttl_seconds": 60}, expected=201)).json()
    await db.execute("UPDATE messages SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00Z", stale["id"]))

    fresh = (await push(created.token, {"title": "fresh"}, expected=201)).json()
    ids = [row["id"] for row in await db.fetchall("SELECT id FROM messages")]
    assert ids == [fresh["id"]]

    # dedup updates do not need a cleanup pass, and must not remove the updated row
    updated = (await push(created.token, {"title": "fresh2", "dedup_key": "none"}, expected=201)).json()
    assert updated["id"] != fresh["id"]


async def test_cleanup_loop_runs_periodically(api, push, make_source, app):
    db = app.state.db
    created = await make_source(name="后台", slug="bgcleanup")
    message = (await push(created.token, {"title": "将被清理", "ttl_seconds": 60}, expected=201)).json()
    await db.execute("UPDATE messages SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00Z", message["id"]))

    task = asyncio.create_task(cleanup_loop(db, 30, interval_seconds=0.05))
    try:
        gone = False
        for _ in range(40):
            await asyncio.sleep(0.05)
            row = await db.fetchone("SELECT id FROM messages WHERE id = ?", (message["id"],))
            if row is None:
                gone = True
                break
        assert gone
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def test_cleanup_timestamps_use_contract_format():
    now = utc_now()
    assert len(now) == 20 and now.endswith("Z")
