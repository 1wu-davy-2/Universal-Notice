"""``/api/v1/api-keys/*`` routes (session authenticated; long-lived push API keys)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from ..auth import SessionContext, get_current_session
from ..db import Database, utc_now
from ..errors import ApiError
from ..models import ApiKeyCreateRequest, ApiKeyListOut, ApiKeyWithKey
from ..security import generate_api_key, hash_token, token_prefix

logger = logging.getLogger("unotify.api_keys")

router = APIRouter(prefix="/api/v1/api-keys", tags=["api-keys"])


def _api_key_dict(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "key_prefix": row["key_prefix"],
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
    }


async def _get_active_key(db: Database, user_id: int, key_id: int) -> Any:
    row = await db.fetchone(
        "SELECT * FROM api_keys WHERE id = ? AND user_id = ?", (key_id, user_id)
    )
    if row is None or row["revoked_at"] is not None:
        raise ApiError(404, "not_found", "api key not found")
    return row


@router.get("", response_model=ApiKeyListOut)
async def list_api_keys(
    request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = request.app.state.db
    rows = await db.fetchall(
        "SELECT * FROM api_keys WHERE user_id = ? AND revoked_at IS NULL ORDER BY id ASC",
        (session.user_id,),
    )
    return {"items": [_api_key_dict(row) for row in rows]}


@router.post("", status_code=201, response_model=ApiKeyWithKey)
async def create_api_key(
    payload: ApiKeyCreateRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    plaintext = generate_api_key()
    now = utc_now()
    async with db.lock:
        key_id = await db.insert(
            "INSERT INTO api_keys (user_id, name, key_hash, key_prefix, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (session.user_id, payload.name, hash_token(plaintext), token_prefix(plaintext), now),
        )
        row = await db.fetchone("SELECT * FROM api_keys WHERE id = ?", (key_id,))
    logger.info("api key created: id=%s name=%s", key_id, payload.name)
    return {"api_key": _api_key_dict(row), "key": plaintext}


@router.post("/{key_id}/rotate", response_model=ApiKeyWithKey)
async def rotate_api_key(
    key_id: int,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    row = await _get_active_key(db, session.user_id, key_id)
    plaintext = generate_api_key()
    await db.execute(
        "UPDATE api_keys SET key_hash = ?, key_prefix = ?, last_used_at = NULL, "
        "revoked_at = NULL WHERE id = ?",
        (hash_token(plaintext), token_prefix(plaintext), int(row["id"])),
    )
    row = await db.fetchone("SELECT * FROM api_keys WHERE id = ?", (int(row["id"]),))
    logger.info("api key rotated: id=%s", key_id)
    return {"api_key": _api_key_dict(row), "key": plaintext}


@router.delete("/{key_id}", status_code=204)
async def revoke_api_key(
    key_id: int,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> Response:
    db: Database = request.app.state.db
    row = await _get_active_key(db, session.user_id, key_id)
    await db.execute(
        "UPDATE api_keys SET revoked_at = ? WHERE id = ?", (utc_now(), int(row["id"]))
    )
    logger.info("api key revoked: id=%s", key_id)
    return Response(status_code=204)
