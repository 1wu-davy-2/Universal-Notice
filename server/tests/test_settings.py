"""v1.1 user settings + quiet hours: GET/PATCH validation and deferral (contract C)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.timeutils import in_quiet_window, next_quiet_end


async def test_get_settings_lazy_default(api, session_token):
    resp = await api.get("/api/v1/settings")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "quiet_hours": {"enabled": False, "start": "23:00", "end": "09:30", "timezone": "Asia/Shanghai"}
    }


async def test_patch_settings_partial_and_full_response(api):
    resp = await api.patch(
        "/api/v1/settings",
        json={"quiet_hours": {"enabled": True, "start": "22:30", "end": "08:00"}},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["quiet_hours"]["enabled"] is True
    assert body["quiet_hours"]["start"] == "22:30"
    assert body["quiet_hours"]["end"] == "08:00"
    assert body["quiet_hours"]["timezone"] == "Asia/Shanghai"

    resp2 = await api.patch("/api/v1/settings", json={"quiet_hours": {"timezone": "Europe/London"}})
    assert resp2.status_code == 200
    assert resp2.json()["quiet_hours"]["timezone"] == "Europe/London"


async def test_patch_invalid_hhmm_rejected(api):
    for bad in ("25:00", "12:60", "9:00", "abc"):
        resp = await api.patch("/api/v1/settings", json={"quiet_hours": {"start": bad}})
        assert resp.status_code == 422, (bad, resp.text)
        assert resp.json()["error"]["code"] == "validation_error"


async def test_patch_invalid_timezone_rejected(api):
    resp = await api.patch("/api/v1/settings", json={"quiet_hours": {"timezone": "Not/Areal/Place"}})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


async def test_settings_require_session(client):
    assert (await client.get("/api/v1/settings")).status_code == 401
    assert (await client.patch("/api/v1/settings", json={"quiet_hours": {}})).status_code == 401


def _window_around_now(tz: ZoneInfo) -> tuple[str, str]:
    now = datetime.now(tz)
    start = (now - timedelta(minutes=60)).strftime("%H:%M")
    end = (now + timedelta(minutes=60)).strftime("%H:%M")
    return start, end


async def test_quiet_hours_defers_non_urgent_but_exempts_urgent(api, push, make_source):
    tz = ZoneInfo("Asia/Shanghai")
    start, end = _window_around_now(tz)
    resp = await api.patch(
        "/api/v1/settings",
        json={"quiet_hours": {"enabled": True, "start": start, "end": end, "timezone": "Asia/Shanghai"}},
    )
    assert resp.status_code == 200, resp.text

    created = await make_source(name="免打扰", slug="quiet")

    deferred = await push(created.token, {"title": "普通", "body": "x", "priority": "default"}, expected=201)
    deferred_detail = (await api.get(f"/api/v1/messages/{deferred.json()['id']}")).json()
    assert deferred_detail["notified_at"] is None

    urgent = await push(created.token, {"title": "紧急", "body": "y", "priority": "urgent"}, expected=201)
    urgent_detail = (await api.get(f"/api/v1/messages/{urgent.json()['id']}")).json()
    assert urgent_detail["notified_at"] is not None

    # disable quiet hours -> immediate again
    await api.patch("/api/v1/settings", json={"quiet_hours": {"enabled": False}})
    immediate = await push(created.token, {"title": "恢复", "body": "z"}, expected=201)
    immediate_detail = (await api.get(f"/api/v1/messages/{immediate.json()['id']}")).json()
    assert immediate_detail["notified_at"] is not None


def test_in_quiet_window():
    tz = ZoneInfo("Asia/Shanghai")
    noon = datetime(2026, 12, 28, 12, 0, tzinfo=tz)
    morning = datetime(2026, 12, 28, 8, 0, tzinfo=tz)
    night = datetime(2026, 12, 28, 23, 30, tzinfo=tz)
    late_night = datetime(2026, 12, 28, 1, 30, tzinfo=tz)

    # normal interval
    assert in_quiet_window(noon, "09:00", "18:00") is True
    assert in_quiet_window(morning, "09:00", "18:00") is False
    assert in_quiet_window(noon, "09:00", "13:00") is True
    # cross-midnight
    assert in_quiet_window(night, "23:00", "09:30") is True
    assert in_quiet_window(late_night, "23:00", "09:30") is True
    assert in_quiet_window(noon, "23:00", "09:30") is False
    # zero-length window never applies
    assert in_quiet_window(noon, "09:30", "09:30") is False


def test_next_quiet_end():
    tz = ZoneInfo("Asia/Shanghai")
    now_local = datetime(2026, 12, 28, 8, 0, tzinfo=tz)
    now_utc = now_local.astimezone(timezone.utc)
    end = next_quiet_end(now_utc, tz, "23:00", "09:30")
    assert end.astimezone(tz).strftime("%H:%M") == "09:30"
