"""Database migrations: v1 -> v2 -> v3 (schedule columns, api_keys table)."""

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
        assert await db.user_version() == 3
        row = await db.fetchone("SELECT notify_at, notified_at, created_at FROM messages WHERE id = '01OLD0001'")
        assert row is not None
        assert row["notify_at"] == "2026-01-01T00:00:00Z"
        assert row["notified_at"] == "2026-01-01T00:00:00Z"
        keys = await db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name='api_keys'")
        assert keys is not None
    finally:
        await db.close()


async def test_migration_v2_to_v3_keeps_data_and_api_keys_usable(tmp_path):
    path = str(tmp_path / "v2.db")
    conn = await aiosqlite.connect(path)
    try:
        await conn.execute(
            """CREATE TABLE users (
              id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, password_hash TEXT,
              created_at TEXT)"""
        )
        await conn.execute(
            "INSERT INTO users (id, username, password_hash, created_at) VALUES (1, 'admin', 'x', '2026-01-01T00:00:00Z')"
        )
        await conn.execute(
            """CREATE TABLE sources (
              id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT UNIQUE, name TEXT, icon TEXT,
              color TEXT, default_priority INTEGER, enabled INTEGER, token_hash TEXT,
              token_prefix TEXT, created_at TEXT)"""
        )
        await conn.execute(
            """CREATE TABLE messages (
              seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, source_id INTEGER,
              title TEXT DEFAULT '', body TEXT DEFAULT '', format TEXT DEFAULT 'text',
              priority INTEGER DEFAULT 3, tags_json TEXT DEFAULT '[]', actions_json TEXT DEFAULT '[]',
              click_url TEXT, code TEXT, dedup_key TEXT, created_at TEXT, updated_at TEXT,
              expires_at TEXT, read_at TEXT, notify_at TEXT, notified_at TEXT)"""
        )
        await conn.execute("PRAGMA user_version = 2")
        await conn.execute(
            "INSERT INTO sources (slug, name, created_at) VALUES ('mail', '邮箱验证码', '2026-01-01T00:00:00Z')"
        )
        await conn.execute(
            "INSERT INTO messages (id, source_id, title, created_at, updated_at) "
            "VALUES ('01OLD0002', 1, 'kept', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        await conn.commit()
    finally:
        await conn.close()

    db = Database(path)
    await db.connect()
    try:
        assert await db.user_version() == 3
        # old data retained
        source = await db.fetchone("SELECT slug FROM sources WHERE id = 1")
        assert source["slug"] == "mail"
        message = await db.fetchone("SELECT title FROM messages WHERE id = '01OLD0002'")
        assert message["title"] == "kept"
        # api_keys table is usable
        await db.execute(
            "INSERT INTO api_keys (user_id, name, key_hash, key_prefix, created_at) "
            "VALUES (1, 'ci', 'x', 'unk_abcd', '2026-01-01T00:00:00Z')"
        )
        row = await db.fetchone("SELECT name FROM api_keys WHERE name = 'ci'")
        assert row["name"] == "ci"
    finally:
        await db.close()

    # reconnect is idempotent: no second migration, no error
    again = Database(path)
    await again.connect()
    try:
        assert await again.user_version() == 3
        assert (await again.fetchone("SELECT name FROM api_keys WHERE name = 'ci'")) is not None
    finally:
        await again.close()


async def test_fresh_db_starts_at_version_3(tmp_path):
    db = Database(str(tmp_path / "fresh.db"))
    await db.connect()
    try:
        assert await db.user_version() == 3
        columns = {row[1] for row in await db.fetchall("PRAGMA table_info(messages)")}
        assert {"notify_at", "notified_at"} <= columns
        settings = await db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name='user_settings'")
        assert settings is not None
        keys = await db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name='api_keys'")
        assert keys is not None
    finally:
        await db.close()
