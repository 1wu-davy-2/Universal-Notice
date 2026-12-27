"""ntfy-compatible ``POST /api/v1/ntfy/{topic}``: header style, JSON style, errors, limits."""

from __future__ import annotations

import json
import re
import time


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_ntfy_header_style_full(api, ntfy, make_source):
    created = await make_source(name="备份", slug="backup", default_priority=3)
    text = "磁盘备份 **成功**，耗时 11 分钟"
    before = int(time.time())
    # HTTP header values are bytes on the wire; non-ASCII titles are sent as UTF-8 bytes.
    resp = await ntfy(
        "backup",
        created.token,
        content=text.encode("utf-8"),
        content_type="text/plain; charset=utf-8",
        headers={
            "Title": "备份完成".encode("utf-8"),
            "Priority": "high",
            "Tags": "white_check_mark, backup ,,",
            "Markdown": "yes",
            "Click": "https://example.com",
            "Actions": "copy, 复制验证码, 482913; view, 打开详情, https://example.com/detail".encode("utf-8"),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["event"] == "message"
    assert body["topic"] == "backup"
    assert body["title"] == "备份完成"
    assert body["message"] == text
    assert body["priority"] == 4
    assert body["tags"] == ["white_check_mark", "backup"]
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", body["id"])
    assert isinstance(body["time"], int)
    assert before - 1 <= body["time"] <= int(time.time()) + 1

    detail = (await api.get(f"/api/v1/messages/{body['id']}")).json()
    assert detail["format"] == "markdown"
    assert detail["title"] == "备份完成"
    assert detail["body"] == text
    assert detail["priority"] == 4
    assert detail["click_url"] == "https://example.com"
    assert detail["tags"] == ["white_check_mark", "backup"]
    assert detail["actions"] == [
        {"type": "copy", "label": "复制验证码", "value": "482913"},
        {"type": "open", "label": "打开详情", "value": "https://example.com/detail"},
    ]
    assert detail["source"]["slug"] == "backup"
    assert detail["read_at"] is None


async def test_ntfy_header_defaults_and_numeric_priority(api, ntfy, make_source):
    created = await make_source(name="默认", slug="plainntfy", default_priority="urgent")
    resp = await ntfy(
        "plainntfy",
        created.token,
        content=b"hello",
        headers={"Priority": "2", "Markdown": "no"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["priority"] == 2
    assert body["title"] == ""
    assert body["tags"] == []

    detail = (await api.get(f"/api/v1/messages/{body['id']}")).json()
    assert detail["format"] == "text"
    assert detail["tags"] == []
    assert detail["actions"] == []

    # no Priority header -> falls back to the source default ("urgent" == 5)
    resp2 = await ntfy("plainntfy", created.token, content=b"second")
    assert resp2.status_code == 200
    assert resp2.json()["priority"] == 5

    # invalid priority header falls back to the source default as well
    resp3 = await ntfy("plainntfy", created.token, content=b"third", headers={"Priority": "99"})
    assert resp3.status_code == 200
    assert resp3.json()["priority"] == 5

    # ASCII title header works as-is
    resp4 = await ntfy("plainntfy", created.token, content=b"fourth", headers={"Title": "Backup done"})
    assert resp4.status_code == 200
    assert resp4.json()["title"] == "Backup done"


async def test_ntfy_markdown_variants(api, ntfy, make_source):
    created = await make_source(name="MD", slug="mdntfy")
    for value, expected in (
        ("yes", "markdown"),
        ("1", "markdown"),
        ("true", "markdown"),
        ("TRUE", "markdown"),
        ("no", "text"),
        ("", "text"),
    ):
        resp = await ntfy("mdntfy", created.token, content=b"x", headers={"Markdown": value})
        assert resp.status_code == 200, resp.text
        detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
        assert detail["format"] == expected, value


async def test_ntfy_actions_invalid_items_are_ignored(api, ntfy, make_source):
    created = await make_source(name="动作", slug="actionntfy")
    actions_header = (
        "bogus, item; copy, 复制, 12345; view, 坏链接, javascript:alert(1); onlytwo, parts; "
        "view, 打开, https://example.com"
    )
    resp = await ntfy(
        "actionntfy",
        created.token,
        content=b"body",
        headers={"Actions": actions_header.encode("utf-8"), "Tags": " ,, "},
    )
    assert resp.status_code == 200, resp.text
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["actions"] == [
        {"type": "copy", "label": "复制", "value": "12345"},
        {"type": "open", "label": "打开", "value": "https://example.com"},
    ]


async def test_ntfy_actions_are_capped_at_three(api, ntfy, make_source):
    created = await make_source(name="动作上限", slug="actioncap")
    header = "; ".join(f"copy, label{i}, v{i}" for i in range(5))
    resp = await ntfy("actioncap", created.token, content=b"body", headers={"Actions": header})
    assert resp.status_code == 200, resp.text
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert [action["value"] for action in detail["actions"]] == ["v0", "v1", "v2"]


async def test_ntfy_invalid_click_header_is_ignored(api, ntfy, make_source):
    created = await make_source(name="点击", slug="clickntfy")
    resp = await ntfy("clickntfy", created.token, content=b"body", headers={"Click": "javascript:alert(1)"})
    assert resp.status_code == 200
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["click_url"] is None


async def test_ntfy_json_style(api, ntfy, make_source):
    created = await make_source(name="JSON", slug="jsonntfy")
    payload = {
        "title": "磁盘告警",
        "message": "磁盘 **快满了**",
        "priority": "urgent",
        "tags": ["disk", "alert"],
        "click": "https://example.com/disk",
        "markdown": True,
    }
    resp = await ntfy(
        "jsonntfy",
        created.token,
        content=json.dumps(payload).encode("utf-8"),
        content_type="application/json; charset=utf-8",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["title"] == "磁盘告警"
    assert body["message"] == "磁盘 **快满了**"
    assert body["priority"] == 5
    assert body["tags"] == ["disk", "alert"]
    assert body["topic"] == "jsonntfy"
    assert body["event"] == "message"

    detail = (await api.get(f"/api/v1/messages/{body['id']}")).json()
    assert detail["format"] == "markdown"
    assert detail["click_url"] == "https://example.com/disk"
    assert detail["code"] is None
    assert detail["actions"] == []


async def test_ntfy_json_numeric_priority_and_plain_text(api, ntfy, make_source):
    created = await make_source(name="JSON2", slug="jsonntfy2")
    resp = await ntfy(
        "jsonntfy2",
        created.token,
        content=json.dumps({"message": "plain", "priority": 2}).encode("utf-8"),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["priority"] == 2
    assert body["title"] == ""
    assert body["tags"] == []
    detail = (await api.get(f"/api/v1/messages/{body['id']}")).json()
    assert detail["format"] == "text"


async def test_ntfy_json_validation_errors(ntfy, make_source):
    created = await make_source(name="JSON3", slug="jsonntfy3")

    missing_message = await ntfy(
        "jsonntfy3", created.token, content=b'{"title": "x"}', content_type="application/json"
    )
    assert missing_message.status_code == 422
    assert missing_message.json()["error"]["code"] == "validation_error"

    bad_json = await ntfy("jsonntfy3", created.token, content=b"{oops", content_type="application/json")
    assert bad_json.status_code == 422

    bad_priority = await ntfy(
        "jsonntfy3", created.token, content=b'{"message":"x","priority":"mega"}', content_type="application/json"
    )
    assert bad_priority.status_code == 422

    bad_click = await ntfy(
        "jsonntfy3", created.token, content=b'{"message":"x","click":"javascript:1"}', content_type="application/json"
    )
    assert bad_click.status_code == 422


async def test_ntfy_empty_message_is_validation_error(ntfy, make_source):
    created = await make_source(name="空", slug="emptyntfy")
    resp = await ntfy("emptyntfy", created.token, content=b"   ")
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


async def test_ntfy_topic_not_found(ntfy, make_source):
    created = await make_source(name="存在", slug="exists")
    resp = await ntfy("missing-topic", created.token, content=b"x")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


async def test_ntfy_token_must_match_topic(ntfy, make_source):
    first = await make_source(name="一", slug="topic-a")
    await make_source(name="二", slug="topic-b")
    resp = await ntfy("topic-b", first.token, content=b"x")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


async def test_ntfy_auth_and_disabled_source(api, ntfy, client, make_source, session_token):
    created = await make_source(name="鉴权", slug="authntfy")

    no_token = await client.post("/api/v1/ntfy/authntfy", content=b"x")
    assert no_token.status_code == 401

    bad_token = await ntfy("authntfy", "uns_nope", content=b"x")
    assert bad_token.status_code == 401
    assert bad_token.json()["error"]["code"] == "unauthorized"

    session_as_source = await ntfy("authntfy", session_token, content=b"x")
    assert session_as_source.status_code == 401

    await api.patch(f"/api/v1/sources/{created.id}", json={"enabled": False})
    disabled = await ntfy("authntfy", created.token, content=b"x")
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "forbidden"

    # unknown topic with a valid token -> 404
    other = await make_source(name="健在", slug="alive")
    missing = await ntfy("no-such-topic", other.token, content=b"x")
    assert missing.status_code == 404


async def test_ntfy_respects_body_size_limit(ntfy, make_source, settings):
    created = await make_source(name="大", slug="bigntfy")
    resp = await ntfy("bigntfy", created.token, content=b"a" * (settings.max_body_bytes + 1))
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"


async def test_ntfy_shares_rate_limit_with_notify(app, client, make_source):
    created = await make_source(name="共享限流", slug="sharedlimit")
    await app.state.source_limiter.reset_all()
    headers = _auth(created.token)
    assert (await client.post("/api/v1/notify", json={"title": "a"}, headers=headers)).status_code == 201
    assert (await client.post("/api/v1/ntfy/sharedlimit", content=b"b", headers=headers)).status_code == 200
    assert (await client.post("/api/v1/notify", json={"title": "c"}, headers=headers)).status_code == 201
    limited = await client.post("/api/v1/ntfy/sharedlimit", content=b"d", headers=headers)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert int(limited.headers["retry-after"]) >= 1
