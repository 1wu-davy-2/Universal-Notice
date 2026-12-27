"""Background scheduler: release pending scheduled messages when their time arrives.

A scheduled message stays pending (``notified_at`` NULL) until ``notify_at <= now``;
the tick then marks it delivered and broadcasts a ``message`` frame. The same tick
function is directly awaitable in tests, and the loop survives individual tick errors.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

from .db import Database, utc_now
from .services import get_message

logger = logging.getLogger("unotify.scheduler")


class SchedulerHub(Protocol):
    """Anything that can broadcast a frame to connected WebSocket clients."""

    async def broadcast(self, obj: dict[str, Any]) -> None: ...


async def release_due_messages(db: Database, hub: SchedulerHub | None) -> int:
    """Release every pending message whose ``notify_at`` has passed. Returns the count released."""
    now = utc_now()
    rows = await db.fetchall(
        "SELECT id FROM messages WHERE notified_at IS NULL AND notify_at <= ? ORDER BY seq ASC",
        (now,),
    )
    released = 0
    for row in rows:
        # Mark delivered first so the loaded message (and the broadcast frame) carries notified_at.
        updated = await db.execute(
            "UPDATE messages SET notified_at = ? WHERE id = ? AND notified_at IS NULL",
            (now, row["id"]),
        )
        if not updated:
            continue
        message = await get_message(db, row["id"])
        if message is None:
            continue
        if hub is not None:
            await hub.broadcast({"type": "message", "data": message})
        released += 1
    if released:
        logger.info("scheduler released %d scheduled message(s)", released)
    return released


async def scheduler_loop(
    db: Database,
    hub: SchedulerHub | None,
    interval_seconds: float,
) -> None:
    """Run :func:`release_due_messages` immediately, then every ``interval_seconds``."""
    while True:
        try:
            await release_due_messages(db, hub)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler tick failed; keeping the loop alive")
        await asyncio.sleep(max(0.1, float(interval_seconds)))
