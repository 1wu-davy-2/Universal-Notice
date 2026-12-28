"""Shared push/read service used by both ``/notify`` and the ntfy-compatible endpoint."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from .config import Settings
from .db import Database, utc_after, utc_now
from .errors import ApiError
from .models import is_http_url, normalize_priority
from .sanitize import sanitize_html
from .security import new_ulid
from .svg import validate_icon_svg
from .timeutils import (
    detect_auto_format,
    in_quiet_window,
    next_quiet_end,
    next_remind_time,
    parse_remind_at,
)

logger = logging.getLogger("unotify.services")

MAX_TAGS = 10
MAX_TAG_LENGTH = 24
MAX_ACTIONS = 3
MAX_TITLE_LENGTH = 120
MAX_IMAGE_URL_LENGTH = 2048
MAX_SOURCE_NAME_LENGTH = 40
HEX_COLOR_RE = r"^#[0-9A-Fa-f]{6}$"
AUTO_COPY_LABEL = "复制验证码"
DEFAULT_TIMEZONE = "Asia/Shanghai"

MESSAGE_SELECT = """
SELECT m.seq, m.id, m.source_id, m.title, m.body, m.format, m.priority,
       m.tags_json, m.actions_json, m.click_url, m.code, m.dedup_key,
       m.created_at, m.updated_at, m.expires_at, m.read_at,
       m.notify_at, m.notified_at,
       m.source_name AS override_source_name,
       m.source_icon_svg AS override_source_icon_svg,
       m.source_color AS override_source_color,
       s.slug AS src_slug, s.name AS src_name, s.icon AS src_icon,
       s.icon_svg AS src_icon_svg, s.color AS src_color
FROM messages m
JOIN sources s ON s.id = m.source_id
"""


class Broadcaster(Protocol):
    """Anything that can push a JSON frame to all WebSocket clients."""

    async def broadcast(self, obj: dict[str, Any]) -> None: ...


@dataclass(slots=True)
class PushPayload:
    """Normalised notification content shared by the REST and ntfy entry points."""

    title: str = ""
    body: str = ""
    format: str = "text"
    priority: int | None = None
    tags: list[str] = field(default_factory=list)
    code: str | None = None
    actions: list[dict[str, str]] = field(default_factory=list)
    click_url: str | None = None
    dedup_key: str | None = None
    ttl_seconds: int | None = None
    remind_at: str | None = None
    remind_after_seconds: int | None = None
    remind_time: str | None = None
    source_name: str | None = None
    source_icon_svg: str | None = None
    source_color: str | None = None


@dataclass(slots=True)
class PushResult:
    id: str
    seq: int
    created_at: str
    updated_at: str
    updated: bool
    notify_at: str
    message: dict[str, Any]


# --------------------------------------------------------------------------- serialisation


def message_to_dict(row: Any) -> dict[str, Any]:
    """Serialise a joined message row into the contract ``Message`` shape.

    Push-level ``source_name`` / ``source_icon_svg`` / ``source_color`` overrides
    fall back to the owning source values when absent; the emoji ``icon`` always
    comes from the owning source.
    """
    override_name = row["override_source_name"]
    override_icon_svg = row["override_source_icon_svg"]
    override_color = row["override_source_color"]
    return {
        "id": row["id"],
        "seq": row["seq"],
        "source": {
            "id": row["source_id"],
            "slug": row["src_slug"],
            "name": override_name or row["src_name"],
            "icon": row["src_icon"],
            "icon_svg": override_icon_svg if override_icon_svg is not None else row["src_icon_svg"],
            "color": override_color or row["src_color"],
        },
        "title": row["title"],
        "body": row["body"],
        "format": row["format"],
        "priority": row["priority"],
        "tags": json.loads(row["tags_json"] or "[]"),
        "actions": json.loads(row["actions_json"] or "[]"),
        "click_url": row["click_url"],
        "code": row["code"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "expires_at": row["expires_at"],
        "read_at": row["read_at"],
        "notify_at": row["notify_at"],
        "notified_at": row["notified_at"],
    }


async def get_message(db: Database, message_id: str) -> dict[str, Any] | None:
    row = await db.fetchone(MESSAGE_SELECT + " WHERE m.id = ?", (message_id,))
    return message_to_dict(row) if row is not None else None


async def latest_seq(db: Database) -> int:
    """Max ``seq`` among delivered messages (``notified_at IS NOT NULL``); pending excluded."""
    row = await db.fetchone(
        "SELECT COALESCE(MAX(seq), 0) AS v FROM messages WHERE notified_at IS NOT NULL"
    )
    return int(row["v"]) if row is not None else 0


# --------------------------------------------------------------------------- normalisation


def _validate_actions(actions: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Final defensive validation of action dicts before persisting."""
    cleaned: list[dict[str, str]] = []
    for action in actions:
        atype = action.get("type")
        label = str(action.get("label", ""))[:20]
        value = str(action.get("value", ""))
        if atype not in ("copy", "open"):
            raise ApiError(422, "validation_error", "action type must be 'copy' or 'open'")
        if len(value) > 1024:
            raise ApiError(422, "validation_error", "action value is too long")
        if atype == "open" and not is_http_url(value):
            raise ApiError(422, "validation_error", "open action value must be an http/https URL")
        cleaned.append({"type": atype, "label": label, "value": value})
    return cleaned


def normalize_payload(payload: PushPayload, max_body_bytes: int) -> PushPayload:
    """Apply contract rules: emptiness, size, html sanitising, auto copy action."""
    title = (payload.title or "")[:MAX_TITLE_LENGTH]
    body = payload.body or ""
    if not title.strip() and not body.strip():
        raise ApiError(422, "validation_error", "title and body cannot both be empty")

    fmt = payload.format
    if fmt == "auto":
        fmt = detect_auto_format(body)
    if fmt == "image":
        if not body.strip() or len(body) > MAX_IMAGE_URL_LENGTH or not is_http_url(body.strip()):
            raise ApiError(422, "validation_error", "image body must be an http/https URL (≤2048 chars)")
        body = body.strip()
    if fmt not in ("text", "markdown", "html", "code", "image"):
        fmt = "text"
    if fmt == "html":
        body = sanitize_html(body)

    if len(body.encode("utf-8")) > max_body_bytes:
        raise ApiError(
            413,
            "payload_too_large",
            f"body exceeds {max_body_bytes} bytes",
            details={"max_body_bytes": max_body_bytes},
        )

    priority: int | None = None
    if payload.priority is not None:
        try:
            priority = normalize_priority(payload.priority)
        except ValueError as exc:
            raise ApiError(422, "validation_error", str(exc)) from None

    code = payload.code if payload.code not in (None, "") else None
    if code is not None and len(code) > 256:
        raise ApiError(422, "validation_error", "code is too long")

    actions = _validate_actions(list(payload.actions or []))
    if len(actions) > MAX_ACTIONS:
        raise ApiError(422, "validation_error", f"at most {MAX_ACTIONS} actions are allowed")
    if code is not None and not any(action["type"] == "copy" for action in actions):
        actions.append({"type": "copy", "label": AUTO_COPY_LABEL, "value": code})

    click_url = payload.click_url or None
    if click_url is not None:
        if len(click_url) > 2048 or not is_http_url(click_url):
            raise ApiError(422, "validation_error", "click_url must be an http/https URL")

    tags = [str(tag)[:MAX_TAG_LENGTH] for tag in (payload.tags or [])][:MAX_TAGS]

    dedup_key = payload.dedup_key or None
    if dedup_key is not None and len(dedup_key) > 64:
        raise ApiError(422, "validation_error", "dedup_key is too long")

    ttl = payload.ttl_seconds
    if ttl is not None and not (60 <= int(ttl) <= 2_592_000):
        raise ApiError(422, "validation_error", "ttl_seconds must be between 60 and 2592000")

    source_name = (payload.source_name or "").strip()[:MAX_SOURCE_NAME_LENGTH] or None

    source_icon_svg: str | None = payload.source_icon_svg
    if source_icon_svg is not None:
        source_icon_svg = validate_icon_svg(source_icon_svg.strip())

    source_color = payload.source_color
    if source_color is not None:
        source_color = source_color.strip()
        if not re.fullmatch(HEX_COLOR_RE, source_color):
            raise ApiError(422, "validation_error", "source_color must be a #RRGGBB hex color")

    return PushPayload(
        title=title,
        body=body,
        format=fmt,
        priority=priority,
        tags=tags,
        code=code,
        actions=actions,
        click_url=click_url,
        dedup_key=dedup_key,
        ttl_seconds=int(ttl) if ttl is not None else None,
        remind_at=payload.remind_at,
        remind_after_seconds=payload.remind_after_seconds,
        remind_time=payload.remind_time,
        source_name=source_name,
        source_icon_svg=source_icon_svg,
        source_color=source_color,
    )


# --------------------------------------------------------------------------- schedule


async def get_effective_settings(db: Database) -> dict[str, Any] | None:
    """Return the effective user settings row (personal single-user deployment shares one row)."""
    row = await db.fetchone(
        "SELECT quiet_enabled, quiet_start, quiet_end, timezone FROM user_settings ORDER BY user_id LIMIT 1"
    )
    if row is None:
        return None
    return {
        "enabled": bool(row["quiet_enabled"]),
        "start": row["quiet_start"],
        "end": row["quiet_end"],
        "timezone": row["timezone"],
    }


def _has_remind(payload: PushPayload) -> bool:
    return any(v is not None for v in (payload.remind_at, payload.remind_after_seconds, payload.remind_time))


async def _quiet_hours_deferral(db: Database, priority: int, now_dt: datetime) -> tuple[str, str | None, bool]:
    """Quiet-hours deferral for immediate pushes without an explicit remind schedule."""
    now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    settings_row = await get_effective_settings(db)
    if settings_row is None or not settings_row["enabled"] or priority == 5:
        return now_str, now_str, False
    try:
        tz = ZoneInfo(settings_row["timezone"])
        now_local = now_dt.astimezone(tz)
        if in_quiet_window(now_local, settings_row["start"], settings_row["end"]):
            target = next_quiet_end(now_dt, tz, settings_row["start"], settings_row["end"])
            return target.strftime("%Y-%m-%dT%H:%M:%SZ"), None, True
    except Exception:  # pragma: no cover - malformed settings must not block a push
        logger.exception("quiet-hours evaluation failed; treating as immediate")
    return now_str, now_str, False


async def resolve_schedule(
    db: Database, payload: PushPayload, priority: int, now_dt: datetime, settings: Settings
) -> tuple[str, str | None, bool]:
    """Resolve ``notify_at`` / ``notified_at`` for an incoming push.

    Returns ``(notify_at, notified_at, scheduled)``. ``scheduled`` is True when the
    message must stay pending (``notified_at`` NULL, no immediate broadcast).
    """
    now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    settings_row = await get_effective_settings(db)
    user_tz_name = settings_row["timezone"] if settings_row else DEFAULT_TIMEZONE
    try:
        user_tz = ZoneInfo(user_tz_name)
    except Exception:
        user_tz = ZoneInfo(DEFAULT_TIMEZONE)

    if _has_remind(payload):
        if payload.remind_at is not None:
            try:
                target = parse_remind_at(payload.remind_at, user_tz)
            except Exception as exc:
                raise ApiError(422, "validation_error", f"invalid remind_at: {exc}") from None
        elif payload.remind_after_seconds is not None:
            target = now_dt + timedelta(seconds=payload.remind_after_seconds)
        else:
            try:
                target = next_remind_time(payload.remind_time, now_dt, user_tz)
            except Exception as exc:
                raise ApiError(422, "validation_error", f"invalid remind_time: {exc}") from None
        if target > now_dt:
            notify_at = target.strftime("%Y-%m-%dT%H:%M:%SZ")
            return notify_at, None, True
        # notify_at <= now 视为立即：notify_at 也落为 now（= created_at），不保留过去的 remind 时刻。
        return now_str, now_str, False

    return await _quiet_hours_deferral(db, priority, now_dt)


# --------------------------------------------------------------------------- push


async def push_message(
    db: Database,
    hub: Broadcaster | None,
    settings: Settings,
    source: Any,
    payload: PushPayload,
    *,
    run_cleanup: bool = True,
) -> PushResult:
    """Persist a notification (insert or dedup-update), broadcast it and clean up.

    ``source`` needs ``id`` and ``default_priority`` attributes (see ``auth.SourceContext``).
    """
    # Imported lazily to avoid a circular import at module load time.
    from .cleanup import cleanup_expired

    data = normalize_payload(payload, settings.max_body_bytes)
    priority = data.priority if data.priority is not None else int(source.default_priority)
    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    expires_at = utc_after(data.ttl_seconds) if data.ttl_seconds is not None else None
    tags_json = json.dumps(data.tags, ensure_ascii=False)
    actions_json = json.dumps(data.actions, ensure_ascii=False)

    async with db.lock:
        existing = None
        if data.dedup_key is not None:
            existing = await db.fetchone(
                "SELECT id, seq, created_at, notify_at, notified_at FROM messages "
                "WHERE source_id = ? AND dedup_key = ? AND (expires_at IS NULL OR expires_at > ?) "
                "ORDER BY seq DESC LIMIT 1",
                (source.id, data.dedup_key, now),
            )

        if existing is not None:
            message_id = existing["id"]
            seq = int(existing["seq"])
            created_at = existing["created_at"]
            updated = True

            if _has_remind(data):
                notify_at, notified_at, _scheduled = await resolve_schedule(db, data, priority, now_dt, settings)
            else:
                # Without a fresh remind schedule the original schedule is preserved.
                notify_at = existing["notify_at"] or now
                notified_at = existing["notified_at"]

            await db.execute(
                "UPDATE messages SET title = ?, body = ?, format = ?, priority = ?, tags_json = ?, "
                "actions_json = ?, click_url = ?, code = ?, expires_at = ?, updated_at = ?, read_at = NULL, "
                "notify_at = ?, notified_at = ?, "
                "source_name = COALESCE(?, source_name), "
                "source_icon_svg = COALESCE(?, source_icon_svg), "
                "source_color = COALESCE(?, source_color) "
                "WHERE id = ?",
                (
                    data.title,
                    data.body,
                    data.format,
                    priority,
                    tags_json,
                    actions_json,
                    data.click_url,
                    data.code,
                    expires_at,
                    now,
                    notify_at,
                    notified_at,
                    data.source_name,
                    data.source_icon_svg,
                    data.source_color,
                    message_id,
                ),
            )
        else:
            message_id = new_ulid()
            updated = False
            created_at = now
            notify_at, notified_at, _scheduled = await resolve_schedule(db, data, priority, now_dt, settings)
            seq = await db.insert(
                "INSERT INTO messages (id, source_id, title, body, format, priority, tags_json, "
                "actions_json, click_url, code, dedup_key, created_at, updated_at, expires_at, read_at, "
                "notify_at, notified_at, source_name, source_icon_svg, source_color) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)",
                (
                    message_id,
                    source.id,
                    data.title,
                    data.body,
                    data.format,
                    priority,
                    tags_json,
                    actions_json,
                    data.click_url,
                    data.code,
                    data.dedup_key,
                    now,
                    now,
                    expires_at,
                    notify_at,
                    notified_at,
                    data.source_name,
                    data.source_icon_svg,
                    data.source_color,
                ),
            )

    message = await get_message(db, message_id)
    if message is None:  # pragma: no cover - would indicate a corrupt database
        raise ApiError(500, "internal_error", "message could not be loaded after write")

    deliver = notified_at is not None
    if hub is not None and deliver:
        frame_type = "message_update" if updated else "message"
        await hub.broadcast({"type": frame_type, "data": message})

    if run_cleanup and not updated:
        try:
            deleted = await cleanup_expired(db, settings.retention_days)
            if deleted:
                logger.info("cleanup removed %d message(s) after notify", deleted)
        except Exception:  # pragma: no cover - cleanup must never fail a push
            logger.exception("post-notify cleanup failed")

    return PushResult(
        id=message_id,
        seq=seq,
        created_at=created_at,
        updated_at=now,
        updated=updated,
        notify_at=notify_at,
        message=message,
    )
