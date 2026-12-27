"""``/api/v1/settings`` routes: per-user settings (quiet hours), session authenticated."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ..auth import SessionContext, get_current_session
from ..db import Database, utc_now
from ..errors import ApiError
from ..models import SettingsPatchRequest, SettingsResponse
from ..timeutils import tz_name_supported

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])

DEFAULT_START = "23:00"
DEFAULT_END = "09:30"
DEFAULT_TIMEZONE = "Asia/Shanghai"


async def _ensure_row(db: Database, user_id: int) -> dict[str, Any]:
    """Lazy-initialise the settings row (INSERT OR IGNORE) and return it."""
    await db.execute(
        "INSERT OR IGNORE INTO user_settings (user_id, quiet_enabled, quiet_start, quiet_end, timezone, updated_at) "
        "VALUES (?, 0, ?, ?, ?, ?)",
        (user_id, DEFAULT_START, DEFAULT_END, DEFAULT_TIMEZONE, utc_now()),
    )
    row = await db.fetchone("SELECT quiet_enabled, quiet_start, quiet_end, timezone FROM user_settings WHERE user_id = ?", (user_id,))
    return row


def _row_to_response(row: Any) -> SettingsResponse:
    return SettingsResponse(
        quiet_hours={
            "enabled": bool(row["quiet_enabled"]),
            "start": row["quiet_start"],
            "end": row["quiet_end"],
            "timezone": row["timezone"],
        }
    )


@router.get("", response_model=SettingsResponse)
async def get_settings(request: Request, session: SessionContext = Depends(get_current_session)) -> SettingsResponse:
    db: Database = request.app.state.db
    row = await _ensure_row(db, session.user_id)
    return _row_to_response(row)


@router.patch("", response_model=SettingsResponse)
async def update_settings(
    payload: SettingsPatchRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
) -> SettingsResponse:
    db: Database = request.app.state.db
    await _ensure_row(db, session.user_id)
    qh = payload.quiet_hours

    if qh.timezone is not None and not tz_name_supported(qh.timezone):
        raise ApiError(422, "validation_error", "timezone is not a recognised IANA timezone")

    assignments: list[str] = []
    params: list[Any] = []
    if qh.enabled is not None:
        assignments.append("quiet_enabled = ?")
        params.append(1 if qh.enabled else 0)
    if qh.start is not None:
        assignments.append("quiet_start = ?")
        params.append(qh.start)
    if qh.end is not None:
        assignments.append("quiet_end = ?")
        params.append(qh.end)
    if qh.timezone is not None:
        assignments.append("timezone = ?")
        params.append(qh.timezone)
    if assignments:
        assignments.append("updated_at = ?")
        params.append(utc_now())
        params.append(session.user_id)
        await db.execute(f"UPDATE user_settings SET {', '.join(assignments)} WHERE user_id = ?", params)

    row = await db.fetchone("SELECT quiet_enabled, quiet_start, quiet_end, timezone FROM user_settings WHERE user_id = ?", (session.user_id,))
    return _row_to_response(row)
