"""WebSocket hub (ConnectionManager) and the ``/api/v1/ws`` endpoint (ws-protocol.md)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import APP_VERSION
from .auth import resolve_session
from .db import Database, utc_now
from .services import MESSAGE_SELECT, latest_seq, message_to_dict

logger = logging.getLogger("unotify.ws")

REPLAY_LIMIT = 200
MAX_QUEUE_SIZE = 100
SEND_TIMEOUT_SECONDS = 10.0

router = APIRouter()


@dataclass(eq=False)
class ClientConnection:
    """One WebSocket client: an outgoing queue plus the task that drains it."""

    ws: WebSocket
    queue: "asyncio.Queue[dict[str, Any] | None]"
    writer: asyncio.Task[None] | None = None
    closed: bool = False


class ConnectionManager:
    """Tracks live WebSocket connections and fans out JSON frames to all of them.

    Every connection owns a bounded ``asyncio.Queue`` (``queue_size`` frames, default 100)
    drained by a dedicated writer task. A slow client (send timeout / send error /
    full queue) is dropped and closed without affecting the others.
    """

    def __init__(
        self,
        ping_interval: int = 25,
        *,
        queue_size: int = MAX_QUEUE_SIZE,
        send_timeout: float = SEND_TIMEOUT_SECONDS,
    ) -> None:
        self.ping_interval = max(1, int(ping_interval))
        self.queue_size = max(1, int(queue_size))
        self.send_timeout = float(send_timeout)
        self._connections: set[ClientConnection] = set()

    @property
    def connections(self) -> set[ClientConnection]:
        return self._connections

    def __len__(self) -> int:
        return len(self._connections)

    async def register(self, ws: WebSocket) -> ClientConnection:
        conn = ClientConnection(ws=ws, queue=asyncio.Queue(maxsize=self.queue_size))
        self._connections.add(conn)
        conn.writer = asyncio.create_task(self._writer_loop(conn), name="ws-writer")
        return conn

    def unregister(self, conn: ClientConnection) -> None:
        conn.closed = True
        self._connections.discard(conn)

    def enqueue(self, conn: ClientConnection, obj: dict[str, Any]) -> bool:
        """Queue a frame for one client. Returns ``False`` when the client is closed or full."""
        if conn.closed:
            return False
        try:
            conn.queue.put_nowait(obj)
        except asyncio.QueueFull:
            return False
        return True

    async def broadcast(self, obj: dict[str, Any]) -> None:
        """Send ``obj`` to every connected client (dropping stalled ones)."""
        for conn in list(self._connections):
            if not self.enqueue(conn, obj):
                logger.info("dropping ws connection: send queue full or closed")
                await self.drop(conn)

    async def drop(self, conn: ClientConnection) -> None:
        """Remove a connection and close its socket (safe to call repeatedly)."""
        already_closed = conn.closed
        self.unregister(conn)
        if not already_closed:
            with suppress(Exception):
                await conn.ws.close(code=1011)

    async def _writer_loop(self, conn: ClientConnection) -> None:
        try:
            while True:
                item = await conn.queue.get()
                if item is None:
                    return
                await asyncio.wait_for(conn.ws.send_json(item), timeout=self.send_timeout)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.info("dropping ws connection: send failed or timed out")
            await self.drop(conn)

    async def close_all(self) -> None:
        for conn in list(self._connections):
            conn.closed = True
            with suppress(Exception):
                await conn.ws.close(code=1001)
            if conn.writer is not None and not conn.writer.done():
                conn.writer.cancel()
        self._connections.clear()


# --------------------------------------------------------------------------- endpoint helpers


def _extract_token(ws: WebSocket) -> str | None:
    """``Authorization`` header first, ``?token=`` query parameter as a fallback."""
    header = ws.headers.get("authorization")
    if header:
        parts = header.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    token = ws.query_params.get("token")
    return token.strip() if token and token.strip() else None


def _parse_since_seq(raw: str | None) -> int:
    if not raw:
        return 0
    try:
        value = int(raw)
    except ValueError:
        return 0
    return value if value > 0 else 0


def _now_ms() -> int:
    return int(time.time() * 1000)


async def _ping_loop(conn: ClientConnection, hub: ConnectionManager, interval: int) -> None:
    """Application-level heartbeat: ``{"type":"ping","data":{"t":<ms>}}`` every interval."""
    while not conn.closed:
        await asyncio.sleep(interval)
        if conn.closed:
            return
        if not hub.enqueue(conn, {"type": "ping", "data": {"t": _now_ms()}}):
            logger.info("dropping ws connection: heartbeat could not be queued")
            await hub.drop(conn)
            return


async def _handle_client_frame(conn: ClientConnection, raw: str) -> None:
    try:
        frame = json.loads(raw)
    except ValueError:
        conn.queue.put_nowait({"type": "error", "data": {"code": "bad_request", "message": "invalid frame"}})
        return
    if not isinstance(frame, dict):
        conn.queue.put_nowait({"type": "error", "data": {"code": "bad_request", "message": "invalid frame"}})
        return
    frame_type = frame.get("type")
    if frame_type == "ping":
        conn.queue.put_nowait({"type": "pong", "data": {"t": frame.get("t")}})
    elif frame_type == "ack":
        return  # acknowledgement only refreshes last_seen (handled by caller)
    else:
        conn.queue.put_nowait({"type": "error", "data": {"code": "bad_request", "message": "unknown frame type"}})


# --------------------------------------------------------------------------- endpoint


@router.websocket("/api/v1/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    app = websocket.app
    state = app.state
    db: Database = state.db
    hub: ConnectionManager = state.ws_hub
    settings = state.settings

    await websocket.accept()

    session = await resolve_session(db, _extract_token(websocket))
    if session is None:
        await websocket.close(code=4401, reason="unauthorized")
        return

    since_seq = _parse_since_seq(websocket.query_params.get("since_seq"))
    conn = await hub.register(websocket)
    ping_task: asyncio.Task[None] | None = None

    try:
        current_latest = await latest_seq(db)
        hub.enqueue(
            conn,
            {
                "type": "hello",
                "server_version": APP_VERSION,
                "latest_seq": current_latest,
                "ping_interval": settings.ws_ping_seconds,
            },
        )

        replay_rows = await db.fetchall(
            MESSAGE_SELECT + " WHERE m.seq > ? AND m.notified_at IS NOT NULL ORDER BY m.seq ASC LIMIT ?",
            (since_seq, REPLAY_LIMIT),
        )
        for row in replay_rows:
            hub.enqueue(conn, {"type": "message", "data": message_to_dict(row)})
        hub.enqueue(conn, {"type": "sync_complete", "data": {"latest_seq": current_latest}})

        ping_task = asyncio.create_task(_ping_loop(conn, hub, settings.ws_ping_seconds), name="ws-ping")

        idle_timeout = 3.0 * settings.ws_ping_seconds
        last_seen = time.monotonic()
        while True:
            remaining = last_seen + idle_timeout - time.monotonic()
            if remaining <= 0:
                logger.info("closing ws connection: idle timeout")
                with suppress(Exception):
                    await websocket.close(code=1001, reason="idle timeout")
                break
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=remaining)
            except asyncio.TimeoutError:
                logger.info("closing ws connection: idle timeout")
                with suppress(Exception):
                    await websocket.close(code=1001, reason="idle timeout")
                break
            except WebSocketDisconnect:
                break
            except RuntimeError:
                # socket already disconnected / closed
                break
            last_seen = time.monotonic()
            with suppress(Exception):
                await db.execute(
                    "UPDATE sessions SET last_seen_at = ? WHERE id = ?",
                    (utc_now(), session.session_id),
                )
            if not conn.closed:
                await _handle_client_frame(conn, raw)
    finally:
        if ping_task is not None and not ping_task.done():
            ping_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await ping_task
        hub.unregister(conn)
        if conn.writer is not None and not conn.writer.done():
            conn.writer.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await conn.writer
        with suppress(Exception):
            await websocket.close()
