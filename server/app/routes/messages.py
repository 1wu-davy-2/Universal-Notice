"""``/api/v1/messages/*`` routes (contract §3.5)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request, Response

from ..auth import SessionContext, get_current_session
from ..db import Database, utc_now
from ..errors import ApiError
from ..models import MessageListOut, MessageOut, ReadAllRequest, ReadAllResponse, ReadState
from ..services import MESSAGE_SELECT, get_message, latest_seq, message_to_dict

router = APIRouter(prefix="/api/v1/messages", tags=["messages"])

MAX_LIMIT = 100
AFTER_SEQ_MAX = 200


def escape_like(value: str) -> str:
    """Escape ``%``, ``_`` and ``\\`` for a SQL LIKE pattern (ESCAPE '\\')."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=MessageListOut)
async def list_messages(
    request: Request,
    limit: int = Query(default=30, ge=1, le=MAX_LIMIT),
    before_seq: int | None = Query(default=None),
    after_seq: int | None = Query(default=None),
    source_id: int | None = Query(default=None),
    unread: int | None = Query(default=None, ge=0, le=1),
    q: str | None = Query(default=None, max_length=64),
    include_scheduled: int | None = Query(default=0, ge=0, le=1),
    session: SessionContext = Depends(get_current_session),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    where: list[str] = []
    params: list[Any] = []

    if not include_scheduled:
        # Default: only delivered messages; pending scheduled messages are hidden.
        where.append("m.notified_at IS NOT NULL")

    if source_id is not None:
        where.append("m.source_id = ?")
        params.append(source_id)
    if unread == 1:
        where.append("m.read_at IS NULL")
    if q:
        pattern = f"%{escape_like(q)}%"
        where.append("(m.title LIKE ? ESCAPE '\\' OR m.body LIKE ? ESCAPE '\\')")
        params.extend([pattern, pattern])

    if after_seq is not None:
        # Catch-up mode: ascending order, before_seq is ignored.
        where.append("m.seq > ?")
        params.append(after_seq)
        direction = "ASC"
        effective_limit = min(limit, AFTER_SEQ_MAX)
    else:
        if before_seq is not None:
            where.append("m.seq < ?")
            params.append(before_seq)
        direction = "DESC"
        effective_limit = limit

    clause = f" WHERE {' AND '.join(where)}" if where else ""
    sql = f"{MESSAGE_SELECT}{clause} ORDER BY m.seq {direction} LIMIT ?"
    rows = await db.fetchall(sql, [*params, effective_limit + 1])
    has_more = len(rows) > effective_limit
    rows = rows[:effective_limit]

    return {
        "items": [message_to_dict(row) for row in rows],
        "has_more": has_more,
        "latest_seq": await latest_seq(db),
    }


@router.post("/read-all", response_model=ReadAllResponse)
async def read_all(
    request: Request,
    payload: ReadAllRequest | None = Body(default=None),
    session: SessionContext = Depends(get_current_session),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    now = utc_now()
    if payload is not None and payload.source_id is not None:
        updated = await db.execute(
            "UPDATE messages SET read_at = ? WHERE read_at IS NULL AND source_id = ?",
            (now, payload.source_id),
        )
    else:
        updated = await db.execute("UPDATE messages SET read_at = ? WHERE read_at IS NULL", (now,))
    return {"updated": updated}


@router.get("/{message_id}", response_model=MessageOut)
async def get_message_detail(
    message_id: str, request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    message = await get_message(request.app.state.db, message_id)
    if message is None:
        raise ApiError(404, "not_found", "message not found")
    return message


@router.post("/{message_id}/read", response_model=ReadState)
async def mark_read(
    message_id: str, request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = request.app.state.db
    row = await db.fetchone("SELECT id, read_at FROM messages WHERE id = ?", (message_id,))
    if row is None:
        raise ApiError(404, "not_found", "message not found")
    if row["read_at"] is not None:
        return {"id": message_id, "read_at": row["read_at"]}
    now = utc_now()
    await db.execute("UPDATE messages SET read_at = ? WHERE id = ? AND read_at IS NULL", (now, message_id))
    return {"id": message_id, "read_at": now}


@router.post("/{message_id}/unread", response_model=ReadState)
async def mark_unread(
    message_id: str, request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = request.app.state.db
    row = await db.fetchone("SELECT id FROM messages WHERE id = ?", (message_id,))
    if row is None:
        raise ApiError(404, "not_found", "message not found")
    await db.execute("UPDATE messages SET read_at = NULL WHERE id = ?", (message_id,))
    return {"id": message_id, "read_at": None}


@router.delete("/{message_id}", status_code=204)
async def delete_message(
    message_id: str, request: Request, session: SessionContext = Depends(get_current_session)
) -> Response:
    db: Database = request.app.state.db
    row = await db.fetchone("SELECT id, seq FROM messages WHERE id = ?", (message_id,))
    if row is None:
        raise ApiError(404, "not_found", "message not found")
    await db.execute("DELETE FROM messages WHERE id = ?", (message_id,))
    await request.app.state.ws_hub.broadcast(
        {"type": "message_delete", "data": {"id": row["id"], "seq": int(row["seq"])}}
    )
    return Response(status_code=204)
