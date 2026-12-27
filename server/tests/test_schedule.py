"""v1.1 scheduled reminders: remind_* fields, pending visibility, dedup, scheduler tick (contract B)."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.db import parse_ts
from app.scheduler import release_due_messages
from app.timeutils import next_remind_time


class RecordingHub:
    def __init__(self) -> None:
        self.frames: list[dict] = []

    async def broadcast(self, obj: dict) -> None:
        self.frames.append(obj)

    async def close_all(self) -> None:
        return None


async def test_remind_after_seconds_makes_pending_message(api, push, make_source, app):
    created = await make_source(name="定时", slug="sched")
    resp = await push(
        created.token,
        {"title": "稍后提醒", "body": "n", "remind_after_seconds": 3600},
        expected=201,
    )
    body = resp.json()
    assert body["notify_at"] is not None
    detail = (await api.get(f"/api/v1/messages/{body['id']}")).json()
    assert detail["notified_at"] is None
    assert detail["notify_at"] > detail["created_at"]

    # pending messages are hidden from the default list and excluded from latest_seq
    listing = (await api.get("/api/v1/messages")).json()
    assert all(item["id"] != body["id"] for item in listing["items"])
    assert listing["latest_seq"] == 0

    # include_scheduled=1 returns it
    scheduled = (await api.get("/api/v1/messages", params={"include_scheduled": 1})).json()
    assert any(item["id"] == body["id"] for item in scheduled["items"])


async def test_remind_at_future_is_pending_and_past_is_immediate(api, push, make_source):
    created = await make_source(name="定时时刻", slug="satime")
    future = (datetime.now(timezone.utc).replace(microsecond=0) ).strftime("%Y-%m-%dT%H:%M:%SZ")
    # add an hour
    from datetime import timedelta

    future = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp = await push(created.token, {"title": "f", "body": "x", "remind_at": future}, expected=201)
    pending = resp.json()
    pending_detail = (await api.get(f"/api/v1/messages/{pending['id']}")).json()
    assert pending_detail["notified_at"] is None
    assert pending_detail["notify_at"] == future

    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp2 = await push(created.token, {"title": "p", "body": "y", "remind_at": past}, expected=201)
    delivered = resp2.json()
    delivered_detail = (await api.get(f"/api/v1/messages/{delivered['id']}")).json()
    assert delivered_detail["notified_at"] == delivered_detail["created_at"]
    # notify_at <= now 视为立即：notify_at 也落为 now（= created_at），不保留过去的 remind 时刻。
    assert delivered_detail["notify_at"] == delivered_detail["created_at"]
    assert delivered_detail["notify_at"] != past


async def test_remind_at_naive_is_interpreted_in_user_tz(api, push, make_source):
    created = await make_source(name="无时区", slug="sanaive")
    naive = "2099-01-01T08:00:00"
    resp = await push(created.token, {"title": "n", "body": "x", "remind_at": naive}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["notified_at"] is None
    assert parse_ts(detail["notify_at"]) > datetime.now(timezone.utc)


async def test_remind_time_next_occurrence_is_pending(api, push, make_source):
    tz = ZoneInfo("Asia/Shanghai")
    target = next_remind_time("23:59", datetime.now(timezone.utc), tz)
    hhmm = target.strftime("%H:%M")
    created = await make_source(name="时刻", slug="srtime")
    resp = await push(created.token, {"title": "t", "body": "x", "remind_time": hhmm}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["notified_at"] is None
    assert parse_ts(detail["notify_at"]) > datetime.now(timezone.utc)


async def test_remind_fields_are_mutually_exclusive(push, make_source):
    created = await make_source(name="互斥", slug="mutex")
    cases = [
        {"remind_at": "2099-01-01T00:00:00Z", "remind_after_seconds": 60},
        {"remind_at": "2099-01-01T00:00:00Z", "remind_time": "23:59"},
        {"remind_after_seconds": 60, "remind_time": "23:59"},
    ]
    for payload in cases:
        resp = await push(created.token, {"title": "x", "body": "y", **payload})
        assert resp.status_code == 422, (payload, resp.text)
        assert resp.json()["error"]["code"] == "validation_error"


async def test_invalid_remind_at_and_range_rejected(push, make_source):
    created = await make_source(name="非法定时", slug="badremind")
    bad_at = await push(created.token, {"title": "x", "body": "y", "remind_at": "not-a-date"})
    assert bad_at.status_code == 422
    low = await push(created.token, {"title": "x", "body": "y", "remind_after_seconds": 0})
    assert low.status_code == 422
    high = await push(created.token, {"title": "x", "body": "y", "remind_after_seconds": 2_592_001})
    assert high.status_code == 422
    bad_time = await push(created.token, {"title": "x", "body": "y", "remind_time": "25:99"})
    assert bad_time.status_code == 422


async def test_scheduler_tick_releases_due_message_and_broadcasts(api, push, make_source, app):
    created = await make_source(name="调度器", slug="tick")
    resp = await push(created.token, {"title": "到点", "body": "x", "remind_after_seconds": 3600}, expected=201)
    mid = resp.json()["id"]

    # Force it due in the past, then run a scheduler tick directly.
    past = (datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    await app.state.db.execute("UPDATE messages SET notify_at = ? WHERE id = ?", (past, mid))

    hub = RecordingHub()
    released = await release_due_messages(app.state.db, hub)
    assert released == 1

    detail = (await api.get(f"/api/v1/messages/{mid}")).json()
    assert detail["notified_at"] is not None
    assert any(
        f["type"] == "message" and f["data"]["id"] == mid and f["data"]["notified_at"] is not None
        for f in hub.frames
    )

    # now it appears in the default list and counts toward latest_seq
    listing = (await api.get("/api/v1/messages")).json()
    assert any(item["id"] == mid for item in listing["items"])
    assert listing["latest_seq"] == detail["seq"]


async def test_dedup_back_to_pending_then_delivered(api, push, make_source, app):
    created = await make_source(name="去重定时", slug="dedupsched")
    first = await push(created.token, {"title": "v1", "dedup_key": "k"}, expected=201)
    fid = first.json()["id"]

    # dedup with a future remind -> back to pending, no message_update broadcast
    hub = RecordingHub()
    app.state.ws_hub = hub  # type: ignore[assignment]
    second = await push(created.token, {"title": "v2", "dedup_key": "k", "remind_after_seconds": 3600}, expected=200)
    assert second.json()["id"] == fid
    detail = (await api.get(f"/api/v1/messages/{fid}")).json()
    assert detail["notified_at"] is None
    assert not any(f["type"] == "message_update" for f in hub.frames)

    # dedup without remind keeps the pending schedule
    third = await push(created.token, {"title": "v3", "dedup_key": "k"}, expected=200)
    detail = (await api.get(f"/api/v1/messages/{fid}")).json()
    assert third.json()["id"] == fid
    assert detail["notified_at"] is None

    # past remind -> delivered, broadcasts message_update
    past = (datetime.now(timezone.utc) - __import__("datetime").timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    await push(created.token, {"title": "v4", "dedup_key": "k", "remind_at": past}, expected=200)
    detail = (await api.get(f"/api/v1/messages/{fid}")).json()
    assert detail["notified_at"] is not None
    # 过去时刻视为立即：notify_at 落为本次更新时刻（now），不保留过去的 remind 时刻。
    assert detail["notify_at"] == detail["updated_at"]
    assert detail["notify_at"] != past
    assert any(f["type"] == "message_update" and f["data"]["id"] == fid for f in hub.frames)


async def test_get_read_unread_delete_pending_allowed(api, push, make_source):
    created = await make_source(name="待提醒操作", slug="pendingop")
    resp = await push(created.token, {"title": "p", "body": "x", "remind_after_seconds": 3600}, expected=201)
    mid = resp.json()["id"]

    detail = (await api.get(f"/api/v1/messages/{mid}")).json()
    assert detail["notified_at"] is None

    read = await api.post(f"/api/v1/messages/{mid}/read")
    assert read.status_code == 200 and read.json()["read_at"] is not None
    unread = await api.post(f"/api/v1/messages/{mid}/unread")
    assert unread.status_code == 200 and unread.json()["read_at"] is None

    delete = await api.delete(f"/api/v1/messages/{mid}")
    assert delete.status_code == 204
    assert (await api.get(f"/api/v1/messages/{mid}")).status_code == 404


async def test_ws_replay_excludes_pending(tmp_path):
    from starlette.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    application = create_app(Settings(data_dir=str(tmp_path), admin_password="testpass123", rate_limit_per_min=50))
    with TestClient(application) as client:
        token = client.post("/api/v1/auth/login", json={"username": "admin", "password": "testpass123"}).json()["token"]
        src = client.post("/api/v1/sources", json={"name": "ws", "slug": "ws"}, headers={"Authorization": f"Bearer {token}"})
        src_token = src.json()["token"]
        delivered = client.post(
            "/api/v1/notify", json={"title": "已到", "body": "x"}, headers={"Authorization": f"Bearer {src_token}"}
        ).json()
        client.post(
            "/api/v1/notify",
            json={"title": "待提醒", "body": "y", "remind_after_seconds": 3600},
            headers={"Authorization": f"Bearer {src_token}"},
        )

        with client.websocket_connect("/api/v1/ws?since_seq=0", headers={"Authorization": f"Bearer {token}"}) as ws:
            hello = ws.receive_json()
            assert hello["latest_seq"] == delivered["seq"]
            frames = []
            while True:
                frame = ws.receive_json()
                if frame["type"] == "sync_complete":
                    break
                frames.append(frame)
            seqs = [f["data"]["seq"] for f in frames]
            assert seqs == [delivered["seq"]]
