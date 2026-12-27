"""v1 -> v2 database migration: add schedule columns and backfill old messages."""

from __future__ import annotations

import aiosqlite

from app.db import Database


async def test_migration_v1_to_v2_backfills_notify_columns(tmp_path):
    path = str(tmp_path / "old.db")
    conn = await aiosqlite.connect(path)
    try:
        await conn.execute(
            """CREATE TABLE messages (
              seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, source_id INTEGER,
              title TEXT DEFAULT '', body TEXT DEFAULT '', format TEXT DEFAULT 'text',
              priority INTEGER DEFAULT 3, tags_json TEXT DEFAULT '[]', actions_json TEXT DEFAULT '[]',
              click_url TEXT, code TEXT, dedup_key TEXT, created_at TEXT, updated_at TEXT,
              expires_at TEXT, read_at TEXT)"""
        )
        await conn.execute("PRAGMA user_version = 1")
        await conn.execute(
            "INSERT INTO messages (id, source_id, title, created_at, updated_at) "
            "VALUES ('01OLD0001', 1, 'old', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        await conn.commit()
    finally:
        await conn.close()

    db = Database(path)
    await db.connect()
    try:
        assert await db.user_version() == 2
        row = await db.fetchone("SELECT notify_at, notified_at, created_at FROM messages WHERE id = '01OLD0001'")
        assert row is not None
        assert row["notify_at"] == "2026-01-01T00:00:00Z"
        assert row["notified_at"] == "2026-01-01T00:00:00Z"
    finally:
        await db.close()


async def test_fresh_db_starts_at_version_2(tmp_path):
    db = Database(str(tmp_path / "fresh.db"))
    await db.connect()
    try:
        assert await db.user_version() == 2
        columns = {row[1] for row in await db.fetchall("PRAGMA table_info(messages)")}
        assert {"notify_at", "notified_at"} <= columns
        settings = await db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name='user_settings'")
        assert settings is not None
    finally:
        await db.close()
