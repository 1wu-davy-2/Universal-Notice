"""``/api/v1/notify`` + ``/api/v1/notify/ping`` tests: auth, rate limit, validation, dedup, html, 413."""

from __future__ import annotations

import re

from app.db import parse_ts


async def test_ping_returns_source_without_token(api, client, make_source):
    created = await make_source(name="邮箱验证码", slug="mail", icon="📧", color="#3B82F6", default_priority="high")
    resp = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {created.token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["source"] == created.source
    assert "token" not in body["source"]


async def test_ping_accepts_x_source_token_header_and_rejects_bad_tokens(api, client, make_source):
    created = await make_source(name="标题头", slug="hdr")
    ok = await client.get("/api/v1/notify/ping", headers={"X-Source-Token": created.token})
    assert ok.status_code == 200

    assert (await client.get("/api/v1/notify/ping")).status_code == 401
    bad = await client.get("/api/v1/notify/ping", headers={"Authorization": "Bearer uns_not-a-real-token"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "unauthorized"

    # a session token is not a source token
    session_like = await api.post("/api/v1/auth/login", json={"username": "admin", "password": "testpass123"})
    session_resp = await client.get(
        "/api/v1/notify/ping", headers={"Authorization": f"Bearer {session_like.json()['token']}"}
    )
    assert session_resp.status_code == 401


async def test_disabled_source_is_forbidden(api, client, make_source):
    created = await make_source(name="停用", slug="disabled")
    assert (await api.patch(f"/api/v1/sources/{created.id}", json={"enabled": False})).status_code == 200

    ping = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {created.token}"})
    assert ping.status_code == 403
    assert ping.json()["error"]["code"] == "forbidden"

    notify = await client.post(
        "/api/v1/notify",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {created.token}"},
    )
    assert notify.status_code == 403
    assert notify.json()["error"]["code"] == "forbidden"


# --------------------------------------------------------------------------- create


async def test_notify_creates_message_201(api, push, make_source):
    created = await make_source(name="邮箱验证码", slug="mail", default_priority="high")
    resp = await push(
        created.token,
        {
            "title": "GitHub 验证码",
            "body": "您的验证码是 **482913**",
            "format": "markdown",
            "priority": "urgent",
            "tags": ["验证码", "github"],
            "code": "482913",
            "click_url": "https://github.com/login",
            "ttl_seconds": 600,
        },
        expected=201,
    )
    body = resp.json()
    assert body["updated"] is False
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", body["id"])
    assert isinstance(body["seq"], int) and body["seq"] >= 1
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", body["created_at"])
    assert body["updated_at"] == body["created_at"]

    detail = (await api.get(f"/api/v1/messages/{body['id']}")).json()
    assert detail["id"] == body["id"]
    assert detail["seq"] == body["seq"]
    assert detail["source"] == {
        "id": created.id,
        "slug": "mail",
        "name": "邮箱验证码",
        "icon": "📣",
        "icon_svg": None,
        "color": "#3B82F6",
    }
    assert detail["title"] == "GitHub 验证码"
    assert detail["body"] == "您的验证码是 **482913**"
    assert detail["format"] == "markdown"
    assert detail["priority"] == 5
    assert detail["tags"] == ["验证码", "github"]
    assert detail["actions"] == [{"type": "copy", "label": "复制验证码", "value": "482913"}]
    assert detail["click_url"] == "https://github.com/login"
    assert detail["code"] == "482913"
    assert detail["read_at"] is None
    assert detail["expires_at"] is not None
    delta = (parse_ts(detail["expires_at"]) - parse_ts(detail["created_at"])).total_seconds()
    assert 599 <= delta <= 600.5


async def test_notify_uses_source_default_priority(api, push, make_source):
    created = await make_source(name="低优先", slug="lowprio", default_priority="low")
    resp = await push(created.token, {"title": "无优先级"}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["priority"] == 2
    assert detail["expires_at"] is None
    assert detail["format"] == "text"
    assert detail["body"] == ""
    assert detail["tags"] == []
    assert detail["actions"] == []


async def test_notify_accepts_x_source_token(api, push, make_source):
    created = await make_source(name="头认证", slug="xsrc")
    await push(created.token, {"title": "first"}, expected=201)
    resp = await push(
        created.token, {"title": "via header"}, expected=201, headers={"X-Source-Token": created.token}
    )
    assert resp.json()["updated"] is False


async def test_notify_code_without_actions_adds_copy_and_dedups_existing(api, push, make_source):
    created = await make_source(name="自动动作", slug="autocopy")
    resp = await push(created.token, {"title": "一", "code": "112233"}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["actions"] == [{"type": "copy", "label": "复制验证码", "value": "112233"}]

    explicit = [{"type": "copy", "label": "复制", "value": "445566"}]
    resp = await push(created.token, {"title": "二", "code": "445566", "actions": explicit}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["actions"] == [{"type": "copy", "label": "复制", "value": "445566"}]

    open_action = [{"type": "open", "label": "打开", "value": "https://example.com"}]
    resp = await push(created.token, {"title": "三", "code": "778899", "actions": open_action}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["actions"] == open_action + [{"type": "copy", "label": "复制验证码", "value": "778899"}]


async def test_notify_html_body_is_sanitised(api, push, make_source):
    created = await make_source(name="HTML", slug="htmlsrc")
    dirty = (
        "<p onclick=\"evil()\">你好 <strong>世界</strong></p>"
        "<script>alert('xss')</script>"
        "<style>body{display:none}</style>"
        "<iframe src=\"https://evil.example\"></iframe>"
        "<img src=x onerror=alert(1)>"
        "<a href=\"javascript:alert(1)\">bad</a>"
        "<a href=\"https://example.com\" rel=\"opener\" style=\"color:red\">good</a>"
        "<h2>标题</h2><ul><li>一</li></ul><table><tr><td>格</td></tr></table>"
    )
    resp = await push(created.token, {"title": "清洗", "body": dirty, "format": "html"}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    body = detail["body"]
    assert "<p>你好 <strong>世界</strong></p>" in body
    assert "<script" not in body and "alert('xss')" not in body
    assert "<style" not in body and "display:none" not in body
    assert "<iframe" not in body
    assert "<img" not in body and "onerror" not in body
    assert "javascript:" not in body
    assert 'onclick' not in body
    assert 'style=' not in body
    assert '<a href="https://example.com" rel="noopener noreferrer">good</a>' in body
    assert "<h2>标题</h2>" in body and "<li>一</li>" in body and "<td>格</td>" in body
    assert "<table>" in body


async def test_notify_html_sanitises_markup_only_for_html_format(api, push, make_source):
    created = await make_source(name="纯文本", slug="plain")
    resp = await push(created.token, {"title": "原样", "body": "<b>x</b>", "format": "text"}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["body"] == "<b>x</b>"


# --------------------------------------------------------------------------- validation


async def test_notify_validation_errors(push, make_source):
    created = await make_source(name="校验", slug="validate")
    cases = [
        {},
        {"title": "", "body": "   "},
        {"title": "x" * 121},
        {"title": "ok", "format": "pdf"},
        {"title": "ok", "priority": 6},
        {"title": "ok", "priority": "super"},
        {"title": "ok", "tags": [str(i) for i in range(11)]},
        {"title": "ok", "tags": ["x" * 25]},
        {"title": "ok", "code": "1" * 257},
        {"title": "ok", "actions": [{"type": "copy", "label": "a", "value": "1"}] * 4},
        {"title": "ok", "actions": [{"type": "copy", "label": "x" * 21, "value": "1"}]},
        {"title": "ok", "actions": [{"type": "copy", "label": "a", "value": "1" * 1025}]},
        {"title": "ok", "actions": [{"type": "open", "label": "a", "value": "javascript:alert(1)"}]},
        {"title": "ok", "actions": [{"type": "open", "label": "a", "value": "ftp://example.com"}]},
        {"title": "ok", "actions": [{"type": "share", "label": "a", "value": "1"}]},
        {"title": "ok", "click_url": "javascript:alert(1)"},
        {"title": "ok", "click_url": "ftp://example.com/x"},
        {"title": "ok", "click_url": "https://example.com/" + "a" * 2050},
        {"title": "ok", "dedup_key": "k" * 65},
        {"title": "ok", "ttl_seconds": 59},
        {"title": "ok", "ttl_seconds": 2_592_001},
    ]
    for payload in cases:
        resp = await push(created.token, payload)
        assert resp.status_code == 422, (payload, resp.text)
        assert resp.json()["error"]["code"] == "validation_error"

    # sanity: the same shape without the offending field is accepted
    ok = await push(created.token, {"title": "ok", "ttl_seconds": 60, "priority": "min"}, expected=201)
    assert ok.json()["updated"] is False


async def test_notify_invalid_json_and_non_object_body(push, make_source, client, app):
    created = await make_source(name="坏JSON", slug="badjson")
    headers = {"Authorization": f"Bearer {created.token}"}

    await app.state.source_limiter.reset_all()
    resp = await client.post("/api/v1/notify", content=b"{not json", headers={**headers, "Content-Type": "application/json"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"

    await app.state.source_limiter.reset_all()
    resp = await client.post("/api/v1/notify", json=["a", "list"], headers=headers)
    assert resp.status_code == 422

    await app.state.source_limiter.reset_all()
    resp = await client.post("/api/v1/notify", content=b"", headers=headers)
    assert resp.status_code == 422


# --------------------------------------------------------------------------- size limit


async def test_notify_body_too_large_413(push, make_source, settings):
    created = await make_source(name="大正文", slug="bigbody")
    limit = settings.max_body_bytes
    ok = await push(created.token, {"title": "刚好", "body": "a" * limit}, expected=201)
    assert ok.status_code == 201

    too_big = await push(created.token, {"title": "太大", "body": "a" * (limit + 1)})
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "payload_too_large"

    # multi-byte characters are measured in UTF-8 bytes (3 bytes each)
    multi = await push(created.token, {"title": "中文", "body": "中" * (limit // 3 + 2)})
    assert multi.status_code == 413


# --------------------------------------------------------------------------- dedup


async def test_notify_dedup_updates_in_place(api, push, make_source, app):
    created = await make_source(name="去重", slug="dedup")
    first = (
        await push(
            created.token,
            {"title": "验证码 111", "body": "第一次", "code": "111", "dedup_key": "login-code", "ttl_seconds": 600},
            expected=201,
        )
    ).json()
    assert first["updated"] is False

    # mark as read so we can observe read_at being cleared
    read = await api.post(f"/api/v1/messages/{first['id']}/read")
    assert read.status_code == 200
    assert read.json()["read_at"] is not None

    second_resp = await push(
        created.token,
        {"title": "验证码 222", "body": "第二次", "code": "222", "dedup_key": "login-code", "priority": 5},
        expected=200,
    )
    second = second_resp.json()
    assert second["updated"] is True
    assert second["id"] == first["id"]
    assert second["seq"] == first["seq"]
    assert second["created_at"] == first["created_at"]
    assert second["updated_at"] >= first["updated_at"]

    detail = (await api.get(f"/api/v1/messages/{first['id']}")).json()
    assert detail["title"] == "验证码 222"
    assert detail["body"] == "第二次"
    assert detail["code"] == "222"
    assert detail["priority"] == 5
    assert detail["read_at"] is None
    assert detail["actions"] == [{"type": "copy", "label": "复制验证码", "value": "222"}]
    # without ttl_seconds the deduction window is reset to "no explicit expiry"
    assert detail["expires_at"] is None

    listing = (await api.get("/api/v1/messages")).json()
    assert len(listing["items"]) == 1

    # the same dedup_key on another source is a separate message
    other = await make_source(name="另一个", slug="other")
    third = (await push(other.token, {"title": "另一个来源", "dedup_key": "login-code"}, expected=201)).json()
    assert third["id"] != first["id"]
    assert third["updated"] is False


async def test_notify_dedup_ignores_expired_messages(api, push, make_source, app):
    created = await make_source(name="过期去重", slug="expirededup")
    first = (await push(created.token, {"title": "旧", "dedup_key": "k", "ttl_seconds": 60}, expected=201)).json()
    await app.state.db.execute("UPDATE messages SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00Z", first["id"]))

    second = (await push(created.token, {"title": "新", "dedup_key": "k"}, expected=201)).json()
    assert second["updated"] is False
    assert second["id"] != first["id"]
    assert second["seq"] > first["seq"]
    # the expired row was cleaned up by the post-notify cleanup
    listing = (await api.get("/api/v1/messages")).json()
    assert [item["id"] for item in listing["items"]] == [second["id"]]


async def test_notify_without_dedup_key_always_inserts(push, make_source):
    created = await make_source(name="无去重", slug="nodedup")
    a = (await push(created.token, {"title": "同标题"}, expected=201)).json()
    b = (await push(created.token, {"title": "同标题"}, expected=201)).json()
    assert a["id"] != b["id"]
    assert b["seq"] > a["seq"]


async def test_notify_ttl_sets_expires_at(api, push, make_source):
    created = await make_source(name="TTL", slug="ttl")
    resp = await push(created.token, {"title": "短暂", "ttl_seconds": 120}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    delta = (parse_ts(detail["expires_at"]) - parse_ts(detail["created_at"])).total_seconds()
    assert 119 <= delta <= 120.5


# --------------------------------------------------------------------------- rate limit


async def test_notify_rate_limit_returns_429_with_retry_after(app, client, make_source):
    created = await make_source(name="限流", slug="ratelimit")
    await app.state.source_limiter.reset_all()
    headers = {"Authorization": f"Bearer {created.token}"}
    for index in range(3):  # conftest sets rate_limit_per_min = 3
        resp = await client.post("/api/v1/notify", json={"title": f"m{index}"}, headers=headers)
        assert resp.status_code == 201, resp.text
    limited = await client.post("/api/v1/notify", json={"title": "m3"}, headers=headers)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert int(limited.headers["retry-after"]) >= 1

    # different sources have independent buckets
    other = await make_source(name="限流2", slug="ratelimit2")
    ok = await client.post(
        "/api/v1/notify", json={"title": "ok"}, headers={"Authorization": f"Bearer {other.token}"}
    )
    assert ok.status_code == 201


async def test_notify_rate_limit_runs_before_validation(app, client, make_source):
    created = await make_source(name="限流顺序", slug="ratelimitorder")
    await app.state.source_limiter.reset_all()
    headers = {"Authorization": f"Bearer {created.token}"}
    for _ in range(3):
        resp = await client.post("/api/v1/notify", json={}, headers=headers)  # invalid: no title/body
        assert resp.status_code == 422
    limited = await client.post("/api/v1/notify", json={}, headers=headers)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"


async def test_notify_rate_limit_runs_after_token_check(app, client, make_source):
    created = await make_source(name="限流鉴权", slug="ratelimitauth")
    await app.state.source_limiter.reset_all()
    headers = {"Authorization": f"Bearer {created.token}"}
    for _ in range(3):
        assert (await client.post("/api/v1/notify", json={"title": "x"}, headers=headers)).status_code == 201
    # invalid token still reports 401 (token is checked before the rate limit)
    bad = await client.post("/api/v1/notify", json={"title": "x"}, headers={"Authorization": "Bearer uns_bad"})
    assert bad.status_code == 401
    # the valid source is exhausted
    assert (await client.post("/api/v1/notify", json={"title": "x"}, headers=headers)).status_code == 429
