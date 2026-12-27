"""SQLite access layer: single aiosqlite connection, WAL, foreign keys, write lock."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

import aiosqlite

SCHEMA_VERSION = 1
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now() -> str:
    """Current UTC time in the contract format, e.g. ``2026-12-27T14:00:00Z``."""
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def utc_after(seconds: float) -> str:
    """UTC time ``seconds`` from now in the contract format."""
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).strftime(TIME_FORMAT)


def parse_ts(value: str) -> datetime:
    """Parse a contract timestamp string back into an aware datetime."""
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=timezone.utc)


class Database:
    """Thin wrapper around a single shared aiosqlite connection.

    All timestamps are stored as fixed-width UTC strings so that plain string
    comparison in SQL matches chronological order.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("database is not connected")
        return self._conn

    @property
    def lock(self) -> asyncio.Lock:
        """Lock used to serialise read-modify-write sequences (single writer)."""
        return self._lock

    async def connect(self) -> None:
        if self._conn is not None:
            return
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self.path, isolation_level=None)
        try:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.execute("PRAGMA foreign_keys=ON")
            await conn.execute("PRAGMA busy_timeout=5000")
            await conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            await conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except Exception:
            await conn.close()
            raise
        self._conn = conn

    async def close(self) -> None:
        if self._conn is not None:
            conn, self._conn = self._conn, None
            await conn.close()

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Row | None:
        cur = await self.conn.execute(sql, params)
        try:
            return await cur.fetchone()
        finally:
            await cur.close()

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        cur = await self.conn.execute(sql, params)
        try:
            return list(await cur.fetchall())
        finally:
            await cur.close()

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Run a write statement and return the number of affected rows."""
        cur = await self.conn.execute(sql, params)
        try:
            rowcount = cur.rowcount
            return rowcount if rowcount and rowcount > 0 else 0
        finally:
            await cur.close()

    async def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Run an INSERT statement and return its rowid."""
        cur = await self.conn.execute(sql, params)
        try:
            return int(cur.lastrowid or 0)
        finally:
            await cur.close()

    async def user_version(self) -> int:
        row = await self.fetchone("PRAGMA user_version")
        return int(row[0]) if row is not None else 0
