"""``/api/v1/sources/*`` routes (contract §3.2)."""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from ..auth import SessionContext, get_current_session, source_dict_from_row
from ..db import Database, utc_now
from ..errors import ApiError
from ..models import (
    RotateTokenResponse,
    SourceCreateRequest,
    SourceListOut,
    SourceOut,
    SourceUpdateRequest,
    SourceWithToken,
)
from ..security import generate_source_token, hash_token, token_prefix

logger = logging.getLogger("unotify.sources")

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])

SLUG_MAX_LENGTH = 32
DEFAULT_ICON = "📣"
DEFAULT_COLOR = "#3B82F6"
DEFAULT_PRIORITY = 3


def slugify_name(name: str) -> str:
    """Derive a slug from a display name (contract §2.4)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        slug = "src"
    slug = slug[:SLUG_MAX_LENGTH].strip("-")
    return slug or "src"


async def _get_source_row(db: Database, source_id: int) -> Any:
    row = await db.fetchone("SELECT * FROM sources WHERE id = ?", (source_id,))
    if row is None:
        raise ApiError(404, "not_found", "source not found")
    return row


@router.get("", response_model=SourceListOut)
async def list_sources(
    request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = request.app.state.db
    rows = await db.fetchall("SELECT * FROM sources ORDER BY id ASC")
    return {"items": [source_dict_from_row(row) for row in rows]}


@router.post("", status_code=201, response_model=SourceWithToken)
async def create_source(
    payload: SourceCreateRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    token = generate_source_token()
    now = utc_now()
    icon = payload.icon or DEFAULT_ICON
    color = payload.color or DEFAULT_COLOR
    priority = payload.default_priority if payload.default_priority is not None else DEFAULT_PRIORITY

    async with db.lock:
        if payload.slug is not None:
            if await db.fetchone("SELECT 1 FROM sources WHERE slug = ?", (payload.slug,)):
                raise ApiError(
                    409,
                    "validation_error",
                    "slug already exists",
                    details={"field": "slug", "slug": payload.slug},
                )
            slug = payload.slug
        else:
            base = slugify_name(payload.name)
            slug = base
            counter = 2
            while await db.fetchone("SELECT 1 FROM sources WHERE slug = ?", (slug,)):
                suffix = f"-{counter}"
                slug = base[: SLUG_MAX_LENGTH - len(suffix)].rstrip("-") + suffix
                counter += 1
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", slug):
            raise ApiError(422, "validation_error", "slug is not valid", details={"field": "slug"})

        source_id = await db.insert(
            "INSERT INTO sources (slug, name, icon, icon_svg, color, default_priority, enabled, "
            "token_hash, token_prefix, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (
                slug,
                payload.name,
                icon,
                payload.icon_svg,
                color,
                priority,
                hash_token(token),
                token_prefix(token),
                now,
            ),
        )
        row = await db.fetchone("SELECT * FROM sources WHERE id = ?", (source_id,))

    logger.info("source created: id=%s slug=%s", source_id, slug)
    return {"source": source_dict_from_row(row), "token": token}


@router.get("/{source_id}", response_model=SourceOut)
async def get_source(
    source_id: int, request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = request.app.state.db
    row = await _get_source_row(db, source_id)
    return source_dict_from_row(row)


@router.patch("/{source_id}", response_model=SourceOut)
async def update_source(
    source_id: int,
    payload: SourceUpdateRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    await _get_source_row(db, source_id)

    provided = payload.model_fields_set
    assignments: list[str] = []
    params: list[Any] = []
    if "name" in provided and payload.name is not None:
        assignments.append("name = ?")
        params.append(payload.name)
    if "icon" in provided and payload.icon is not None:
        assignments.append("icon = ?")
        params.append(payload.icon)
    if "icon_svg" in provided:
        # Omitted = untouched; present (null/empty string normalized to None) = clear to NULL.
        assignments.append("icon_svg = ?")
        params.append(payload.icon_svg)
    if "color" in provided and payload.color is not None:
        assignments.append("color = ?")
        params.append(payload.color)
    if "default_priority" in provided and payload.default_priority is not None:
        assignments.append("default_priority = ?")
        params.append(payload.default_priority)
    if "enabled" in provided and payload.enabled is not None:
        assignments.append("enabled = ?")
        params.append(1 if payload.enabled else 0)

    if assignments:
        params.append(source_id)
        await db.execute(f"UPDATE sources SET {', '.join(assignments)} WHERE id = ?", params)
    row = await _get_source_row(db, source_id)
    return source_dict_from_row(row)


@router.delete("/{source_id}", status_code=204)
async def delete_source(
    source_id: int, request: Request, session: SessionContext = Depends(get_current_session)
) -> Response:
    db: Database = request.app.state.db
    await _get_source_row(db, source_id)
    messages = await db.fetchall("SELECT id, seq FROM messages WHERE source_id = ?", (source_id,))
    await db.execute("DELETE FROM sources WHERE id = ?", (source_id,))  # cascades to messages
    hub = request.app.state.ws_hub
    for message in messages:
        await hub.broadcast({"type": "message_delete", "data": {"id": message["id"], "seq": message["seq"]}})
    logger.info("source deleted: id=%s (messages=%d)", source_id, len(messages))
    return Response(status_code=204)


@router.post("/{source_id}/rotate-token", response_model=RotateTokenResponse)
async def rotate_token(
    source_id: int, request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = request.app.state.db
    await _get_source_row(db, source_id)
    token = generate_source_token()
    prefix = token_prefix(token)
    await db.execute(
        "UPDATE sources SET token_hash = ?, token_prefix = ? WHERE id = ?",
        (hash_token(token), prefix, source_id),
    )
    logger.info("source token rotated: id=%s", source_id)
    return {"token": token, "token_prefix": prefix}
