"""Authentication dependencies: session tokens, source tokens, optional session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from .db import Database, utc_now
from .errors import ApiError
from .security import (
    API_KEY_PREFIX,
    SOURCE_TOKEN_PREFIX,
    SESSION_TOKEN_PREFIX,
    generate_source_token,
    hash_token,
    token_prefix,
)

DEFAULT_API_SOURCE_SLUG = "api"
DEFAULT_API_SOURCE_NAME = "API 推送"
DEFAULT_API_SOURCE_ICON = "🔑"
DEFAULT_API_SOURCE_COLOR = "#FF6900"


@dataclass(slots=True)
class SessionContext:
    session_id: int
    user_id: int
    username: str


@dataclass(slots=True)
class SourceContext:
    id: int
    slug: str
    name: str
    icon: str
    color: str
    default_priority: int
    enabled: bool
    token_prefix: str
    created_at: str
    icon_svg: str | None = None

    @classmethod
    def from_row(cls, row: Any) -> "SourceContext":
        keys = row.keys()
        return cls(
            id=int(row["id"]),
            slug=row["slug"],
            name=row["name"],
            icon=row["icon"],
            icon_svg=row["icon_svg"] if "icon_svg" in keys else None,
            color=row["color"],
            default_priority=int(row["default_priority"]),
            enabled=bool(row["enabled"]),
            token_prefix=row["token_prefix"],
            created_at=row["created_at"],
        )

    def as_dict(self) -> dict[str, Any]:
        """Public ``Source`` object (never includes the token or its hash)."""
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "icon": self.icon,
            "icon_svg": self.icon_svg,
            "color": self.color,
            "default_priority": self.default_priority,
            "enabled": self.enabled,
            "token_prefix": self.token_prefix,
            "created_at": self.created_at,
        }


def source_dict_from_row(row: Any) -> dict[str, Any]:
    return SourceContext.from_row(row).as_dict()


def extract_bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if not header:
        return None
    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def extract_source_token(request: Request) -> str | None:
    """``Authorization: Bearer uns_xxx`` or ``X-Source-Token: uns_xxx``."""
    token = extract_bearer_token(request)
    if token:
        return token
    header = request.headers.get("x-source-token")
    return header.strip() if header and header.strip() else None


async def resolve_session(db: Database, token: str | None) -> SessionContext | None:
    """Look up a non-revoked session by token and refresh ``last_seen_at``."""
    if not token or not token.startswith(SESSION_TOKEN_PREFIX):
        return None
    row = await db.fetchone(
        "SELECT s.id AS session_id, s.user_id AS user_id, u.username AS username "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.revoked_at IS NULL",
        (hash_token(token),),
    )
    if row is None:
        return None
    await db.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (utc_now(), int(row["session_id"])))
    return SessionContext(
        session_id=int(row["session_id"]),
        user_id=int(row["user_id"]),
        username=row["username"],
    )


async def get_current_session(request: Request) -> SessionContext:
    """FastAPI dependency: requires a valid session token, else 401 ``unauthorized``."""
    token = extract_bearer_token(request)
    if not token:
        raise ApiError(401, "unauthorized", "missing session token")
    context = await resolve_session(request.app.state.db, token)
    if context is None:
        raise ApiError(401, "unauthorized", "invalid or revoked session token")
    return context


async def get_optional_session(request: Request) -> SessionContext | None:
    """FastAPI dependency: returns the session when present and valid, otherwise ``None``."""
    token = extract_bearer_token(request)
    if not token:
        return None
    return await resolve_session(request.app.state.db, token)


async def authenticate_source(request: Request) -> SourceContext:
    """Validate a source token (401 invalid, 403 disabled)."""
    token = extract_source_token(request)
    if not token or not token.startswith(SOURCE_TOKEN_PREFIX):
        raise ApiError(401, "unauthorized", "missing source token")
    db: Database = request.app.state.db
    row = await db.fetchone("SELECT * FROM sources WHERE token_hash = ?", (hash_token(token),))
    if row is None:
        raise ApiError(401, "unauthorized", "invalid source token")
    if not row["enabled"]:
        raise ApiError(403, "forbidden", "source is disabled")
    return SourceContext.from_row(row)


async def get_source(request: Request) -> SourceContext:
    """FastAPI dependency wrapper around :func:`authenticate_source`."""
    return await authenticate_source(request)


@dataclass(slots=True)
class PushCredential:
    """Resolved push credential for ``/notify`` and ``/notify/ping``."""

    kind: str  # "source" | "api_key"
    source: SourceContext | None
    api_key_id: int | None
    user_id: int | None
    key_prefix: str | None


def extract_push_token(request: Request) -> str | None:
    """``Authorization: Bearer <token>``, ``X-API-Key`` or legacy ``X-Source-Token``."""
    token = extract_bearer_token(request)
    if token:
        return token
    header = request.headers.get("x-api-key")
    if header and header.strip():
        return header.strip()
    legacy = request.headers.get("x-source-token")
    return legacy.strip() if legacy and legacy.strip() else None


async def authenticate_push(request: Request) -> PushCredential:
    """Validate a push credential (source token ``uns_`` or API key ``unk_``)."""
    db: Database = request.app.state.db
    token = extract_push_token(request)
    if not token:
        raise ApiError(401, "unauthorized", "missing push credential")

    if token.startswith(API_KEY_PREFIX):
        row = await db.fetchone("SELECT * FROM api_keys WHERE key_hash = ?", (hash_token(token),))
        if row is None or row["revoked_at"] is not None:
            raise ApiError(401, "unauthorized", "invalid api key")
        return PushCredential(
            kind="api_key",
            source=None,
            api_key_id=int(row["id"]),
            user_id=int(row["user_id"]),
            key_prefix=row["key_prefix"],
        )

    if token.startswith(SOURCE_TOKEN_PREFIX):
        row = await db.fetchone("SELECT * FROM sources WHERE token_hash = ?", (hash_token(token),))
        if row is None:
            raise ApiError(401, "unauthorized", "invalid source token")
        if not row["enabled"]:
            raise ApiError(403, "forbidden", "source is disabled")
        return PushCredential(
            kind="source",
            source=SourceContext.from_row(row),
            api_key_id=None,
            user_id=None,
            key_prefix=None,
        )

    raise ApiError(401, "unauthorized", "invalid push credential")


async def resolve_push_source(db: Database, slug: str | None) -> SourceContext:
    """Resolve the source for a push.

    Explicit ``slug`` is validated against the ``sources`` table. When omitted, the
    default ``api`` source is created idempotently (name ``API 推送``, icon ``🔑``,
    color ``#FF6900``); its random source token plaintext is discarded on creation.
    """
    if slug is not None:
        row = await db.fetchone("SELECT * FROM sources WHERE slug = ?", (slug,))
        if row is None:
            raise ApiError(422, "validation_error", "source not found", details={"field": "source", "source": slug})
        if not row["enabled"]:
            raise ApiError(403, "forbidden", "source is disabled")
        return SourceContext.from_row(row)

    async with db.lock:
        row = await db.fetchone("SELECT * FROM sources WHERE slug = ?", (DEFAULT_API_SOURCE_SLUG,))
        if row is None:
            token = generate_source_token()
            await db.execute(
                "INSERT INTO sources (slug, name, icon, color, default_priority, enabled, "
                "token_hash, token_prefix, created_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    DEFAULT_API_SOURCE_SLUG,
                    DEFAULT_API_SOURCE_NAME,
                    DEFAULT_API_SOURCE_ICON,
                    DEFAULT_API_SOURCE_COLOR,
                    3,
                    hash_token(token),
                    token_prefix(token),
                    utc_now(),
                ),
            )
            row = await db.fetchone("SELECT * FROM sources WHERE slug = ?", (DEFAULT_API_SOURCE_SLUG,))
        elif not row["enabled"]:
            raise ApiError(403, "forbidden", "source is disabled")
    return SourceContext.from_row(row)
