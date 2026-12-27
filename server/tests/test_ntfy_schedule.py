"""v1.1 ntfy compatibility: Delay / X-Remind-At / X-Remind-Time and PUT method (contract B10)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.timeutils import parse_delay_seconds


def test_parse_delay_seconds():
    assert parse_delay_seconds("30s") == 30
    assert parse_delay_seconds("10m") == 600
    assert parse_delay_seconds("2h") == 7200
    assert parse_delay_seconds("1d") == 86_400
    assert parse_delay_seconds("1h30m") == 5_400
    assert parse_delay_seconds("45") == 45
    assert parse_delay_seconds("") is None
    assert parse_delay_seconds("bogus") is None
    assert parse_delay_seconds("1x") is None


async def test_ntfy_delay_header_defers_message(api, ntfy, make_source):
    created = await make_source(name="ntfy定时", slug="ntfydelay")
    resp = await ntfy(
        created.source["slug"],
        created.token,
        content="稍后",
        headers={"Delay": "1h30m"},
    )
    assert resp.status_code == 200, resp.text
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["notified_at"] is None


async def test_ntfy_x_remind_at_defers_message(api, ntfy, make_source):
    created = await make_source(name="ntfy时刻", slug="ntfyat")
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp = await ntfy(created.source["slug"], created.token, content="at", headers={"X-Remind-At": future})
    assert resp.status_code == 200
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["notified_at"] is None


async def test_ntfy_x_remind_time_defers_message(api, ntfy, make_source):
    created = await make_source(name="ntfy时点", slug="ntfytime")
    resp = await ntfy(created.source["slug"], created.token, content="time", headers={"X-Remind-Time": "23:59"})
    assert resp.status_code == 200
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["notified_at"] is None


async def test_ntfy_invalid_delay_is_ignored_and_immediate(api, ntfy, make_source):
    created = await make_source(name="ntfy坏延迟", slug="ntfybad")
    resp = await ntfy(created.source["slug"], created.token, content="x", headers={"Delay": "not-a-delay"})
    assert resp.status_code == 200
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["notified_at"] is not None


async def test_ntfy_put_method_accepted(app, client, make_source):
    created = await make_source(name="ntfyPUT", slug="ntfyput")
    await app.state.source_limiter.reset_all()
    resp = await client.put(
        f"/api/v1/ntfy/{created.source['slug']}",
        content=b"put body",
        headers={"Authorization": f"Bearer {created.token}", "Content-Type": "text/plain"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["event"] == "message"
