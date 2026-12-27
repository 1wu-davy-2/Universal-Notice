"""v1.1 format rules: ``image`` URL validation and ``auto`` format detection (contract A)."""

from __future__ import annotations

from app.timeutils import detect_auto_format


async def test_image_accepts_http_url_body(api, push, make_source):
    created = await make_source(name="图片", slug="img")
    resp = await push(
        created.token,
        {"title": "截图", "body": "https://example.com/shots/a.png", "format": "image"},
        expected=201,
    )
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["format"] == "image"
    assert detail["body"] == "https://example.com/shots/a.png"
    assert detail["notify_at"] is not None
    assert detail["notified_at"] is not None


async def test_image_rejects_non_http_url(push, make_source):
    created = await make_source(name="图片坏", slug="imgbad")
    for bad in ("ftp://example.com/a.png", "javascript:alert(1)", "not-a-url", ""):
        resp = await push(created.token, {"title": "x", "body": bad, "format": "image"})
        assert resp.status_code == 422, (bad, resp.text)
        assert resp.json()["error"]["code"] == "validation_error"


async def test_image_rejects_overlong_url(push, make_source):
    created = await make_source(name="图片长", slug="imglong")
    long_url = "https://example.com/" + "a" * 2048
    resp = await push(created.token, {"title": "x", "body": long_url, "format": "image"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


async def test_image_supports_actions_and_click_url(api, push, make_source):
    created = await make_source(name="图片动作", slug="imgact")
    resp = await push(
        created.token,
        {
            "title": "截图",
            "body": "https://example.com/b.png",
            "format": "image",
            "click_url": "https://example.com/page",
            "actions": [{"type": "open", "label": "查看", "value": "https://example.com/b.png"}],
        },
        expected=201,
    )
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["click_url"] == "https://example.com/page"
    assert detail["actions"][0]["type"] == "open"


def test_detect_auto_format():
    assert detect_auto_format("<p>hello <b>x</b></p>") == "html"
    assert detect_auto_format("</div>") == "html"
    assert detect_auto_format("**bold** and - item") == "markdown"
    assert detect_auto_format("# 标题\n- 一") == "markdown"
    assert detect_auto_format("```python\nprint(1)\n```") == "markdown"
    assert detect_auto_format("| a | b |\n|---|---|") == "markdown"
    assert detect_auto_format("[link](https://example.com)") == "markdown"
    assert detect_auto_format("1. 有序列表") == "markdown"
    assert detect_auto_format("plain 普通文本") == "text"
    assert detect_auto_format("") == "text"


async def test_auto_html_is_sanitised(api, push, make_source):
    created = await make_source(name="自动HTML", slug="autohtml")
    dirty = "<p onclick=\"x()\">hi <b>ok</b></p><script>alert(1)</script>"
    resp = await push(created.token, {"title": "auto", "body": dirty, "format": "auto"}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["format"] == "html"
    assert "<b>ok</b>" in detail["body"]
    assert "script" not in detail["body"].lower()
    assert "onclick" not in detail["body"]


async def test_auto_markdown_and_text(api, push, make_source):
    created = await make_source(name="自动文本", slug="autotext")
    md = await push(created.token, {"title": "m", "body": "**加粗** 内容", "format": "auto"}, expected=201)
    assert (await api.get(f"/api/v1/messages/{md.json()['id']}")).json()["format"] == "markdown"
    tx = await push(created.token, {"title": "t", "body": "普通一句话", "format": "auto"}, expected=201)
    assert (await api.get(f"/api/v1/messages/{tx.json()['id']}")).json()["format"] == "text"
