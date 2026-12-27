"""Message expiry / retention cleanup (runs after each notify and hourly in the background)."""

from __future__ import annotations

import asyncio
import logging

from .db import Database, utc_after, utc_now

logger = logging.getLogger("unotify.cleanup")

CLEANUP_INTERVAL_SECONDS = 3600.0


async def cleanup_expired(db: Database, retention_days: int) -> int:
    """Delete expired messages and messages older than ``retention_days``.

    ``retention_days <= 0`` means "keep forever" (only expired messages are removed).
    Returns the number of deleted rows.
    """
    now = utc_now()
    if retention_days and retention_days > 0:
        cutoff = utc_after(-retention_days * 86400)
        return await db.execute(
            "DELETE FROM messages WHERE (expires_at IS NOT NULL AND expires_at < ?) OR created_at < ?",
            (now, cutoff),
        )
    return await db.execute(
        "DELETE FROM messages WHERE expires_at IS NOT NULL AND expires_at < ?",
        (now,),
    )


async def cleanup_loop(
    db: Database,
    retention_days: int,
    interval_seconds: float = CLEANUP_INTERVAL_SECONDS,
) -> None:
    """Background task: run :func:`cleanup_expired` immediately and then every interval."""
    while True:
        try:
            deleted = await cleanup_expired(db, retention_days)
            if deleted:
                logger.info("periodic cleanup removed %d message(s)", deleted)
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - keep the loop alive
            logger.exception("periodic cleanup failed")
        await asyncio.sleep(interval_seconds)
