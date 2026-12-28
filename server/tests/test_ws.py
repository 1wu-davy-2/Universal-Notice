"""WebSocket protocol tests using Starlette's synchronous TestClient (real ASGI handshake)."""

from __future__ import annotations

import time

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app

ADMIN = {"username": "admin", "password": "testpass123"}
WS_PATH = "/api/v1/ws"


def build_client(tmp_path, **overrides) -> TestClient:
    params = dict(
        data_dir=str(tmp_path),
        admin_password=ADMIN["password"],
        rate_limit_per_min=50,
        max_body_bytes=4096,
    )
    params.update(overrides)
    return TestClient(create_app(Settings(**params)))


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(client: TestClient) -> str:
    resp = client.post("/api/v1/auth/login", json=ADMIN)
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def make_source(client: TestClient, token: str, name: str = "邮件", slug: str = "mail") -> str:
    resp = client.post("/api/v1/sources", json={"name": name, "slug": slug}, headers=auth_header(token))
    assert resp.status_code == 201, resp.text
    return resp.json()["token"]


def notify(client: TestClient, source_token: str, payload: dict) -> dict:
    resp = client.post("/api/v1/notify", json=payload, headers=auth_header(source_token))
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_ws_hello_sync_complete_ping_pong_and_errors(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            assert ws.receive_json() == {
                "type": "hello",
                "server_version": "1.4.0",
                "latest_seq": 0,
                "ping_interval": 25,
            }
            assert ws.receive_json() == {"type": "sync_complete", "data": {"latest_seq": 0}}

            ws.send_json({"type": "ping", "t": 1798284000123})
            assert ws.receive_json() == {"type": "pong", "data": {"t": 1798284000123}}

            ws.send_json({"type": "ack", "seq": 0})  # silently accepted
            ws.send_text("this is not json")
            error = ws.receive_json()
            assert error["type"] == "error"
            assert error["data"]["code"] == "bad_request"

            ws.send_json({"type": "ping", "t": 42})
            assert ws.receive_json() == {"type": "pong", "data": {"t": 42}}


def test_ws_query_token_is_accepted(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        with client.websocket_connect(f"{WS_PATH}?token={token}") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            assert ws.receive_json()["type"] == "sync_complete"


def test_ws_header_token_takes_priority_over_query(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        with client.websocket_connect(f"{WS_PATH}?token=un_invalid", headers=auth_header(token)) as ws:
            assert ws.receive_json()["type"] == "hello"


def test_ws_auth_failures_close_4401(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        for url, headers in (
            (WS_PATH, {}),
            (f"{WS_PATH}?token=un_bogus", {}),
            (WS_PATH, auth_header("uns_not-a-session")),
        ):
            with client.websocket_connect(url, headers=headers) as ws:
                with pytest.raises(WebSocketDisconnect) as excinfo:
                    ws.receive_json()
                assert excinfo.value.code == 4401

        # a revoked session cannot connect either
        logout = client.post("/api/v1/auth/logout", headers=auth_header(token))
        assert logout.status_code == 204
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            with pytest.raises(WebSocketDisconnect) as excinfo:
                ws.receive_json()
            assert excinfo.value.code == 4401


def test_ws_replays_messages_after_since_seq_in_ascending_order(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        source_token = make_source(client, token)
        created = [notify(client, source_token, {"title": f"m{i}", "body": f"body{i}"}) for i in range(3)]

        with client.websocket_connect(f"{WS_PATH}?since_seq=1", headers=auth_header(token)) as ws:
            hello = ws.receive_json()
            assert hello["latest_seq"] == 3
            frames = [ws.receive_json() for _ in range(3)]
            assert [frame["type"] for frame in frames] == ["message", "message", "sync_complete"]
            assert [frame["data"]["seq"] for frame in frames[:2]] == [2, 3]
            assert frames[0]["data"]["id"] == created[1]["id"]
            assert frames[1]["data"]["id"] == created[2]["id"]
            assert frames[0]["data"]["source"] == {
                "id": frames[0]["data"]["source"]["id"],
                "slug": "mail",
                "name": "邮件",
                "icon": "📣",
                "icon_svg": None,
                "color": "#3B82F6",
            }
            assert frames[0]["data"]["tags"] == [] and frames[0]["data"]["actions"] == []
            assert frames[-1] == {"type": "sync_complete", "data": {"latest_seq": 3}}


def test_ws_replay_from_zero_returns_everything(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        source_token = make_source(client, token)
        notify(client, source_token, {"title": "one"})
        notify(client, source_token, {"title": "two"})
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            assert ws.receive_json()["latest_seq"] == 2
            first = ws.receive_json()
            second = ws.receive_json()
            sync = ws.receive_json()
            assert [first["data"]["seq"], second["data"]["seq"]] == [1, 2]
            assert sync["type"] == "sync_complete"


def test_ws_broadcasts_message_update_and_delete(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        source_token = make_source(client, token)
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            assert ws.receive_json()["type"] == "hello"
            assert ws.receive_json()["type"] == "sync_complete"

            first = notify(client, source_token, {"title": "第一条", "dedup_key": "k"})
            frame = ws.receive_json()
            assert frame["type"] == "message"
            assert frame["data"]["id"] == first["id"]
            assert frame["data"]["seq"] == first["seq"]
            assert frame["data"]["title"] == "第一条"

            updated = notify(client, source_token, {"title": "更新后", "dedup_key": "k", "priority": "high"})
            assert updated["updated"] is True
            update_frame = ws.receive_json()
            assert update_frame["type"] == "message_update"
            assert update_frame["data"]["id"] == first["id"]
            assert update_frame["data"]["seq"] == first["seq"]
            assert update_frame["data"]["title"] == "更新后"
            assert update_frame["data"]["priority"] == 4

            resp = client.delete(f"/api/v1/messages/{first['id']}", headers=auth_header(token))
            assert resp.status_code == 204
            delete_frame = ws.receive_json()
            assert delete_frame == {
                "type": "message_delete",
                "data": {"id": first["id"], "seq": first["seq"]},
            }


def test_ws_broadcast_fans_out_to_multiple_connections(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        source_token = make_source(client, token)
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws1:
            ws1.receive_json()
            ws1.receive_json()
            with client.websocket_connect(f"{WS_PATH}?token={token}") as ws2:
                ws2.receive_json()
                ws2.receive_json()
                created = notify(client, source_token, {"title": "广播"})
                for ws in (ws1, ws2):
                    frame = ws.receive_json()
                    assert frame["type"] == "message"
                    assert frame["data"]["id"] == created["id"]


def test_ws_ntfy_and_source_delete_also_broadcast(tmp_path):
    client = build_client(tmp_path)
    with client:
        token = login(client)
        source_token = make_source(client, token, name="备份", slug="backup")
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            ws.receive_json()
            ws.receive_json()
            resp = client.post(
                "/api/v1/ntfy/backup",
                content=b"from ntfy",
                headers={**auth_header(source_token), "Title": "ntfy-title"},
            )
            assert resp.status_code == 200, resp.text
            message_id = resp.json()["id"]
            frame = ws.receive_json()
            assert frame["type"] == "message"
            assert frame["data"]["id"] == message_id
            assert frame["data"]["title"] == "ntfy-title"

            # deleting the source cascades and broadcasts message_delete for its messages
            source_id = frame["data"]["source"]["id"]
            deleted = client.delete(f"/api/v1/sources/{source_id}", headers=auth_header(token))
            assert deleted.status_code == 204
            delete_frame = ws.receive_json()
            assert delete_frame == {
                "type": "message_delete",
                "data": {"id": message_id, "seq": frame["data"]["seq"]},
            }


def test_ws_server_pings_and_idle_timeout_closes_1001(tmp_path):
    client = build_client(tmp_path, ws_ping_seconds=1)
    with client:
        token = login(client)
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            hello = ws.receive_json()
            assert hello["ping_interval"] == 1
            assert ws.receive_json()["type"] == "sync_complete"

            pings: list[dict] = []
            close_code: int | None = None
            while True:
                try:
                    frame = ws.receive_json()
                except WebSocketDisconnect as exc:
                    close_code = exc.code
                    break
                if frame["type"] == "ping":
                    pings.append(frame)

            assert close_code == 1001
            assert len(pings) >= 2
            assert all(isinstance(p["data"]["t"], int) for p in pings)
            # timestamps are milliseconds
            assert all(p["data"]["t"] > 1_600_000_000_000 for p in pings)


def test_ws_client_frames_keep_connection_alive(tmp_path):
    client = build_client(tmp_path, ws_ping_seconds=1)
    with client:
        token = login(client)
        with client.websocket_connect(WS_PATH, headers=auth_header(token)) as ws:
            ws.receive_json()
            ws.receive_json()
            pings = 0
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                ws.send_json({"type": "ping", "t": int(time.time() * 1000)})
                frame = ws.receive_json()
                if frame["type"] == "pong":
                    pings += 1
                time.sleep(0.4)
            assert pings >= 3
            # still open: a fresh ping still gets a pong (not closed with 1001)
            ws.send_json({"type": "ping", "t": 7})
            deadline = time.monotonic() + 2.0
            got_pong = False
            while time.monotonic() < deadline and not got_pong:
                frame = ws.receive_json()
                if frame["type"] == "pong" and frame["data"]["t"] == 7:
                    got_pong = True
            assert got_pong
