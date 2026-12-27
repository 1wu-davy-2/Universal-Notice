"""Pure schedule / format helpers, kept side-effect free so they are easy to unit-test.

All datetimes are aware datetimes; the contract timestamp strings are UTC ``Z``.
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_HTML_TAG_RE = re.compile(r"<\/?[a-zA-Z][^>]*>")
_MD_HEADING_RE = re.compile(r"^#\s", re.M)
_MD_BULLET_RE = re.compile(r"^-\s", re.M)
_MD_ORDERED_RE = re.compile(r"^\d+\.\s", re.M)
_MD_TABLE_RE = re.compile(r"^\s*\|.*\|\s*$", re.M)
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(https?://")
_DELAY_RE = re.compile(r"(\d+)\s*(d|h|m|s|ms)?")


def parse_hhmm(value: str) -> tuple[int, int]:
    """Validate an ``HH:MM`` string; return ``(hour, minute)`` or raise ``ValueError``."""
    if not HHMM_RE.match(value):
        raise ValueError("time must be HH:MM (00:00-23:59)")
    hour, minute = value.split(":")
    return int(hour), int(minute)


def parse_iso8601(value: str) -> datetime:
    """Parse an ISO-8601 timestamp (accepting a trailing ``Z``); raise ``ValueError``."""
    text = (value or "").strip()
    if not text:
        raise ValueError("timestamp is empty")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def parse_remind_at(value: str, tz: ZoneInfo) -> datetime:
    """Parse ``remind_at``: a naive ISO timestamp is interpreted in ``tz``, then normalised to UTC."""
    text = (value or "").strip()
    if not text:
        raise ValueError("remind_at is empty")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(timezone.utc)


def next_remind_time(hhmm: str, now_utc: datetime, tz: ZoneInfo) -> datetime:
    """Next ``HH:MM`` strictly after ``now_utc`` in ``tz``; return an aware UTC datetime."""
    hour, minute = parse_hhmm(hhmm)
    now_local = now_utc.astimezone(tz)
    candidate = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now_local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def parse_delay_seconds(value: str) -> int | None:
    """Parse an ntfy ``Delay`` value.

    Accepts ``30s``, ``10m``, ``2h``, ``1d``, combos like ``1h30m``, and a bare
    integer (seconds). Invalid values return ``None`` (caller treats it as immediate).
    """
    text = (value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    unit_seconds = {"d": 86_400, "h": 3_600, "m": 60, "s": 1, "ms": 0.001}
    matches = list(_DELAY_RE.finditer(text))
    if not matches:
        return None
    consumed = "".join(m.group(0) for m in matches)
    if consumed != text:
        return None
    total = 0.0
    for match in matches:
        amount = int(match.group(1))
        unit = match.group(2) or "s"
        if unit not in unit_seconds:
            return None
        total += amount * unit_seconds[unit]
    return max(1, round(total))


def detect_auto_format(body: str) -> str:
    """Resolve ``format=auto`` to a concrete stored format: ``html`` / ``markdown`` / ``text``."""
    if not body:
        return "text"
    if _HTML_TAG_RE.search(body):
        return "html"
    if "```" in body:
        return "markdown"
    if _MD_HEADING_RE.search(body) or "**" in body or _MD_BULLET_RE.search(body):
        return "markdown"
    if _MD_ORDERED_RE.search(body) or _MD_TABLE_RE.search(body) or _MD_LINK_RE.search(body):
        return "markdown"
    return "text"


def in_quiet_window(now_local: datetime, start: str, end: str) -> bool:
    """True when ``now_local`` falls inside the ``[start, end)`` quiet window."""
    if not HHMM_RE.match(start) or not HHMM_RE.match(end):
        return False
    start_h, start_m = parse_hhmm(start)
    end_h, end_m = parse_hhmm(end)
    start_t, end_t = time(start_h, start_m), time(end_h, end_m)
    if start_t == end_t:
        return False  # zero-length window never applies
    now_t = now_local.timetz().replace(tzinfo=None)
    if start_t < end_t:
        return start_t <= now_t < end_t
    # Crosses midnight: [start, 24:00) or [00:00, end)
    return now_t >= start_t or now_t < end_t


def next_quiet_end(now_utc: datetime, tz: ZoneInfo, start: str, end: str) -> datetime:
    """Next quiet-window end after ``now_utc`` (UTC). Assumes :func:`in_quiet_window` is true."""
    end_h, end_m = parse_hhmm(end)
    now_local = now_utc.astimezone(tz)
    candidate = now_local.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if candidate <= now_local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def tz_name_supported(tz_name: str) -> bool:
    """True when ``tz_name`` is a recognised IANA timezone."""
    try:
        ZoneInfo(tz_name)
    except Exception:
        return False
    return True
