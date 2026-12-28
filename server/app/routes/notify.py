"""Push endpoints: ``/api/v1/notify``, ``/api/v1/notify/ping`` and ntfy-compatible ``/api/v1/ntfy/{topic}``."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.datastructures import Headers

from ..auth import SourceContext, authenticate_push, resolve_push_source
from ..db import Database, utc_now
from ..errors import ApiError, validation_error_from_pydantic
from ..models import ActionModel, MessageFormat, NotifyRequest, NtfyJsonBody, normalize_priority
from ..ratelimit import SlidingWindowLimiter
from ..security import hash_token
from ..services import PushPayload, push_message
from ..timeutils import HHMM_RE, parse_delay_seconds, parse_iso8601

logger = logging.getLogger("unotify.notify")

router = APIRouter(prefix="/api/v1", tags=["notify"])

MARKDOWN_TRUTHY = {"yes", "1", "true"}


def _state(request: Request) -> Any:
    return request.app.state


async def _enforce_rate_limit(request: Request, source: SourceContext) -> None:
    limiter: SlidingWindowLimiter = _state(request).source_limiter
    allowed, retry_after = await limiter.allow(f"src:{source.id}")
    if not allowed:
        raise ApiError(
            429,
            "rate_limited",
            "source rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )


async def _parse_json_body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise ApiError(422, "validation_error", "request body must be valid JSON") from None
    if not isinstance(data, dict):
        raise ApiError(422, "validation_error", "request body must be a JSON object")
    return data


def _payload_from_notify(model: NotifyRequest) -> PushPayload:
    return PushPayload(
        title=model.title or "",
        body=model.body or "",
        format=model.format,
        priority=model.priority,
        tags=list(model.tags or []),
        code=model.code,
        actions=[action.model_dump() for action in (model.actions or [])],
        click_url=model.click_url,
        dedup_key=model.dedup_key,
        ttl_seconds=model.ttl_seconds,
        remind_at=model.remind_at,
        remind_after_seconds=model.remind_after_seconds,
        remind_time=model.remind_time,
        source_name=model.source_name,
        source_icon_svg=model.source_icon_svg,
        source_color=model.source_color,
    )


async def _touch_api_key(db: Database, api_key_id: int | None) -> None:
    """Stamp ``last_used_at`` after a successful push (revoked keys are skipped)."""
    if api_key_id is None:
        return
    await db.execute(
        "UPDATE api_keys SET last_used_at = ? WHERE id = ? AND revoked_at IS NULL",
        (utc_now(), api_key_id),
    )


@router.post("/notify")
async def notify(request: Request) -> JSONResponse:
    """Publish a notification.

    Source token (``uns_``) order: token -> rate limit -> payload validation ->
    body size -> persist (v1.1 preserved). API key (``unk_``) order: credential
    check -> payload validation -> source resolution -> rate limit -> persist;
    ``last_used_at`` is stamped only after a successful push.
    """
    credential = await authenticate_push(request)
    if credential.kind == "source":
        await _enforce_rate_limit(request, credential.source)

    data = await _parse_json_body(request)
    try:
        model = NotifyRequest.model_validate(data)
    except ValidationError as exc:
        raise validation_error_from_pydantic(exc) from None

    if credential.source is not None:
        source = credential.source
    else:
        source = await resolve_push_source(_state(request).db, model.source)
    if credential.kind == "api_key":
        await _enforce_rate_limit(request, source)

    result = await push_message(
        _state(request).db,
        _state(request).ws_hub,
        _state(request).settings,
        source,
        _payload_from_notify(model),
    )
    await _touch_api_key(_state(request).db, credential.api_key_id)
    body = {
        "id": result.id,
        "seq": result.seq,
        "created_at": result.created_at,
        "updated_at": result.updated_at,
        "updated": result.updated,
        "notify_at": result.notify_at,
    }
    return JSONResponse(body, status_code=200 if result.updated else 201)


@router.get("/notify/ping")
async def notify_ping(request: Request) -> dict[str, Any]:
    credential = await authenticate_push(request)
    if credential.source is not None:
        source = credential.source
    else:
        source = await resolve_push_source(_state(request).db, None)
    return {"ok": True, "source": source.as_dict()}


# --------------------------------------------------------------------------- ntfy compatibility


def _header_text(headers: Headers, name: str) -> str:
    """Read a header as UTF-8 text.

    HTTP header bytes reach ASGI servers as latin-1 text; ntfy clients commonly send
    UTF-8 header values (e.g. Chinese titles), so undo the latin-1 decoding when possible.
    """
    raw = headers.get(name)
    if not raw:
        return ""
    try:
        return raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw


def _ntfy_parse_actions(raw: str | None) -> list[dict[str, str]]:
    """Parse ntfy ``Actions`` header: ``action, label, value`` items separated by ``;``.

    ``view`` maps to ``open``, ``copy`` stays ``copy``; unparsable items are ignored.
    """
    if not raw:
        return []
    actions: list[dict[str, str]] = []
    for item in raw.split(";"):
        parts = [part.strip() for part in item.split(",")]
        if len(parts) < 3:
            continue
        raw_type, label, value = parts[0].lower(), parts[1], parts[2]
        if raw_type in ("view", "open"):
            atype = "open"
            if not label:
                label = "打开"
            action = {"type": atype, "label": label[:20], "value": value[:1024]}
            try:
                ActionModel.model_validate(action)
            except ValidationError:
                continue  # e.g. non-http(s) URL
        elif raw_type == "copy":
            action = {"type": "copy", "label": (label or "复制")[:20], "value": value[:1024]}
        else:
            continue
        actions.append(action)
        if len(actions) >= 3:
            break
    return actions


def _ntfy_parse_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    tags = [part.strip()[:24] for part in raw.split(",") if part.strip()]
    return tags[:10]


def _ntfy_priority(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    try:
        return normalize_priority(raw.strip())
    except ValueError:
        return None


def _ntfy_click(raw: str | None) -> str | None:
    if not raw:
        return None
    value = raw.strip()
    if not value or len(value) > 2048:
        return None
    try:
        ActionModel.model_validate({"type": "open", "label": "open", "value": value})
    except ValidationError:
        return None
    return value


def _payload_from_ntfy_headers(headers: Headers, body_text: str) -> PushPayload:
    markdown = _header_text(headers, "markdown").strip().lower() in MARKDOWN_TRUTHY
    return PushPayload(
        title=_header_text(headers, "title")[:120],
        body=body_text,
        format="markdown" if markdown else "text",
        priority=_ntfy_priority(_header_text(headers, "priority")),
        tags=_ntfy_parse_tags(_header_text(headers, "tags")),
        actions=_ntfy_parse_actions(_header_text(headers, "actions")),
        click_url=_ntfy_click(_header_text(headers, "click")),
    )


def _apply_ntfy_schedule(headers: Headers, payload: PushPayload) -> None:
    """Map ntfy schedule headers onto the payload; invalid values are ignored (treated immediate).

    Precedence: ``Delay`` -> ``X-Remind-At`` -> ``X-Remind-Time`` (mutually exclusive).
    """
    delay = parse_delay_seconds(_header_text(headers, "delay"))
    if delay is not None:
        payload.remind_after_seconds = delay
        return

    raw_at = _header_text(headers, "x-remind-at")
    if raw_at:
        try:
            parse_iso8601(raw_at)
            payload.remind_at = raw_at
            return
        except Exception:
            pass

    raw_time = _header_text(headers, "x-remind-time")
    if raw_time and HHMM_RE.match(raw_time):
        payload.remind_time = raw_time


def _payload_from_ntfy_json(model: NtfyJsonBody) -> PushPayload:
    priority: int | None = None
    if model.priority is not None:
        try:
            priority = normalize_priority(model.priority)
        except ValueError:
            raise ApiError(422, "validation_error", "invalid priority") from None
    click = (model.click or "").strip() or None
    if click is not None and _ntfy_click(click) is None:
        raise ApiError(422, "validation_error", "click must be an http/https URL")
    fmt: MessageFormat = "markdown" if model.markdown else "text"
    return PushPayload(
        title=(model.title or "")[:120],
        body=model.message,
        format=fmt,
        priority=priority,
        tags=[tag[:24] for tag in (model.tags or [])][:10],
        click_url=click,
    )


@router.post("/ntfy/{topic}")
@router.put("/ntfy/{topic}")
async def ntfy_publish(topic: str, request: Request) -> JSONResponse:
    token = None
    header = request.headers.get("authorization")
    if header:
        parts = header.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            token = parts[1].strip()
    if not token:
        token = (request.headers.get("x-source-token") or "").strip() or None
    if not token:
        raise ApiError(401, "unauthorized", "missing source token")

    db: Database = _state(request).db
    token_row = await db.fetchone("SELECT * FROM sources WHERE token_hash = ?", (hash_token(token),))
    if token_row is None:
        raise ApiError(401, "unauthorized", "invalid source token")
    if not token_row["enabled"]:
        raise ApiError(403, "forbidden", "source is disabled")
    row = await db.fetchone("SELECT * FROM sources WHERE slug = ?", (topic,))
    if row is None:
        raise ApiError(404, "not_found", "topic not found")
    if int(row["id"]) != int(token_row["id"]):
        raise ApiError(403, "forbidden", "source token does not match topic")
    source = SourceContext.from_row(row)

    await _enforce_rate_limit(request, source)

    content_type = request.headers.get("content-type", "").lower()
    raw_body = await request.body()
    if "application/json" in content_type:
        if not raw_body:
            raise ApiError(422, "validation_error", "request body must be valid JSON")
        try:
            data = json.loads(raw_body)
        except (ValueError, UnicodeDecodeError):
            raise ApiError(422, "validation_error", "request body must be valid JSON") from None
        if not isinstance(data, dict):
            raise ApiError(422, "validation_error", "request body must be a JSON object")
        try:
            model = NtfyJsonBody.model_validate(data)
        except ValidationError as exc:
            raise validation_error_from_pydantic(exc) from None
        payload = _payload_from_ntfy_json(model)
    else:
        body_text = raw_body.decode("utf-8", errors="replace")
        payload = _payload_from_ntfy_headers(request.headers, body_text)

    _apply_ntfy_schedule(request.headers, payload)

    result = await push_message(_state(request).db, _state(request).ws_hub, _state(request).settings, source, payload)
    message = result.message
    response_body = {
        "id": result.id,
        "time": int(time.time()),
        "event": "message",
        "topic": source.slug,
        "title": message["title"],
        "message": message["body"],
        "priority": message["priority"],
        "tags": message["tags"],
    }
    return JSONResponse(response_body, status_code=200)
