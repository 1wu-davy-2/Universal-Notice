"""``/api/v1/auth/*`` routes (contract §3.1)."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from .. import APP_VERSION
from ..auth import SessionContext, get_current_session
from ..config import Settings
from ..db import Database, utc_after, utc_now
from ..errors import ApiError
from ..models import (
    LoginRequest,
    MeOut,
    PairingCodeOut,
    PairRequest,
    PasswordChangeRequest,
    TokenResponse,
)
from ..ratelimit import SlidingWindowLimiter
from ..security import (
    generate_pairing_code,
    generate_session_token,
    hash_password,
    hash_token,
    token_prefix,
    verify_password,
)

logger = logging.getLogger("unotify.auth")

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

MAX_PAIRING_ATTEMPTS = 5


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """A throwaway hash so unknown usernames cost the same time as wrong passwords."""
    return hash_password("unotify-dummy-password")


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _state(request: Request) -> Any:
    return request.app.state


async def _create_session(db: Database, user_id: int, device_name: str) -> str:
    token = generate_session_token()
    now = utc_now()
    await db.execute(
        "INSERT INTO sessions (user_id, token_hash, token_prefix, device_name, created_at, last_seen_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, hash_token(token), token_prefix(token), device_name, now, now),
    )
    return token


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request) -> dict[str, Any]:
    db: Database = _state(request).db
    limiter: SlidingWindowLimiter = _state(request).login_limiter
    key = f"login:{_client_ip(request)}"

    allowed, retry_after = await limiter.peek(key)
    if not allowed:
        raise ApiError(
            429,
            "rate_limited",
            "too many failed login attempts",
            headers={"Retry-After": str(retry_after)},
        )

    row = await db.fetchone(
        "SELECT id, username, password_hash FROM users WHERE username = ?", (payload.username,)
    )
    stored_hash = row["password_hash"] if row is not None else _dummy_hash()
    password_ok = verify_password(payload.password, stored_hash)
    if row is None or not password_ok:
        await limiter.record(key)
        logger.info("failed login attempt for username=%r", payload.username)
        raise ApiError(401, "unauthorized", "invalid username or password")

    await limiter.reset(key)
    token = await _create_session(db, int(row["id"]), "")
    return {"token": token, "user": {"id": int(row["id"]), "username": row["username"]}}


@router.post("/pair", response_model=TokenResponse)
async def pair(payload: PairRequest, request: Request) -> dict[str, Any]:
    db: Database = _state(request).db
    code_hash = hash_token(payload.code)
    now = utc_now()

    async with db.lock:
        row = await db.fetchone("SELECT * FROM pairing_codes WHERE code_hash = ?", (code_hash,))
        if row is None:
            # Unknown code: count the failed guess against the newest still-unused code,
            # so 5 wrong guesses in a row invalidate the active pairing code.
            await db.execute(
                "UPDATE pairing_codes SET attempts = attempts + 1 WHERE code_hash = ("
                "SELECT code_hash FROM pairing_codes WHERE used_at IS NULL "
                "ORDER BY expires_at DESC LIMIT 1)"
            )
            raise ApiError(400, "pairing_invalid", "pairing code is invalid")

        if row["used_at"] is not None:
            raise ApiError(400, "pairing_invalid", "pairing code has already been used")

        if row["expires_at"] <= now:
            await db.execute(
                "UPDATE pairing_codes SET attempts = attempts + 1 WHERE code_hash = ?", (code_hash,)
            )
            raise ApiError(410, "pairing_expired", "pairing code has expired")

        if int(row["attempts"]) >= MAX_PAIRING_ATTEMPTS:
            raise ApiError(400, "pairing_invalid", "pairing code is invalid")

        user = await db.fetchone("SELECT id, username FROM users WHERE id = ?", (int(row["user_id"]),))
        if user is None:
            raise ApiError(400, "pairing_invalid", "pairing code is invalid")

        await db.execute("UPDATE pairing_codes SET used_at = ? WHERE code_hash = ?", (now, code_hash))
        token = await _create_session(db, int(user["id"]), payload.device_name)

    logger.info("paired new device session for user=%s", user["username"])
    return {"token": token, "user": {"id": int(user["id"]), "username": user["username"]}}


@router.post("/logout", status_code=204)
async def logout(
    request: Request, session: SessionContext = Depends(get_current_session)
) -> Response:
    db: Database = _state(request).db
    await db.execute("UPDATE sessions SET revoked_at = ? WHERE id = ?", (utc_now(), session.session_id))
    return Response(status_code=204)


@router.get("/me", response_model=MeOut)
async def me(session: SessionContext = Depends(get_current_session)) -> dict[str, Any]:
    return {
        "id": session.user_id,
        "username": session.username,
        "server_version": APP_VERSION,
        "ws_path": "/api/v1/ws",
    }


@router.post("/password", status_code=204)
async def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> Response:
    db: Database = _state(request).db
    row = await db.fetchone("SELECT password_hash FROM users WHERE id = ?", (session.user_id,))
    if row is None or not verify_password(payload.old_password, row["password_hash"]):
        # A wrong old password is a validation failure of the request body (401 stays reserved
        # for invalid/revoked session tokens, so clients do not log the user out on a typo).
        raise ApiError(
            422,
            "validation_error",
            "old password is incorrect",
            details={"field": "old_password"},
        )

    new_hash = hash_password(payload.new_password)
    now = utc_now()
    async with db.lock:
        await db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, session.user_id))
        # Revoke every other active session of this user, keep the current one.
        await db.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND id <> ? AND revoked_at IS NULL",
            (now, session.user_id, session.session_id),
        )
    logger.info("password changed for user=%s", session.username)
    return Response(status_code=204)


@router.post("/pairing-code", response_model=PairingCodeOut)
async def create_pairing_code(
    request: Request, session: SessionContext = Depends(get_current_session)
) -> dict[str, Any]:
    db: Database = _state(request).db
    settings: Settings = _state(request).settings
    code = generate_pairing_code()
    now = utc_now()
    expires_at = utc_after(settings.pairing_ttl_seconds)

    async with db.lock:
        # A user only ever has one valid pairing code: creating a new one overrides old ones.
        await db.execute(
            "DELETE FROM pairing_codes WHERE user_id = ? OR expires_at < ?",
            (session.user_id, now),
        )
        await db.execute(
            "INSERT INTO pairing_codes (code_hash, user_id, expires_at, used_at, attempts) "
            "VALUES (?, ?, ?, NULL, 0)",
            (hash_token(code), session.user_id, expires_at),
        )
    return {"code": code, "expires_at": expires_at}
