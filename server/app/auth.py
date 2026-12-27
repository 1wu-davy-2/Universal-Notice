"""Authentication dependencies: session tokens, source tokens, optional session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from .db import Database, utc_now
from .errors import ApiError
from .security import SOURCE_TOKEN_PREFIX, SESSION_TOKEN_PREFIX, hash_token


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

    @classmethod
    def from_row(cls, row: Any) -> "SourceContext":
        return cls(
            id=int(row["id"]),
            slug=row["slug"],
            name=row["name"],
            icon=row["icon"],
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
