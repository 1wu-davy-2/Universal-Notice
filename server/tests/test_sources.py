"""Sources CRUD, slug generation, validation, rotate-token and cascade delete."""

from __future__ import annotations

import re


async def test_sources_require_session(client):
    assert (await client.get("/api/v1/sources")).status_code == 401
    assert (await client.post("/api/v1/sources", json={"name": "x"})).status_code == 401
    assert (await client.get("/api/v1/sources/1")).status_code == 401


async def test_create_source_returns_plaintext_token_once(api, client, session_token):
    resp = await api.post("/api/v1/sources", json={"name": "邮箱验证码", "slug": "mail", "icon": "📧", "color": "#3B82F6", "default_priority": "high"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["token"].startswith("uns_")
    assert len(data["token"]) == 47
    source = data["source"]
    assert source["id"] == 1
    assert source["slug"] == "mail"
    assert source["name"] == "邮箱验证码"
    assert source["icon"] == "📧"
    assert source["color"] == "#3B82F6"
    assert source["default_priority"] == 4
    assert source["enabled"] is True
    assert source["token_prefix"] == data["token"][:10]
    assert "token" not in source
    assert "token_hash" not in source

    listed = await api.get("/api/v1/sources")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0] == source
    assert "uns_" + data["token"][4:] not in listed.text  # plaintext token never listed


async def test_source_defaults(api):
    resp = await api.post("/api/v1/sources", json={"name": "默认来源"})
    assert resp.status_code == 201
    source = resp.json()["source"]
    assert source["icon"] == "🔔"
    assert source["color"] == "#3B82F6"
    assert source["default_priority"] == 3
    assert re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", source["slug"])


async def test_slug_generated_from_name_with_dedup_suffixes(api):
    first = (await api.post("/api/v1/sources", json={"name": "GitHub 验证码"})).json()["source"]
    assert first["slug"] == "github"
    second = (await api.post("/api/v1/sources", json={"name": "GitHub 通知"})).json()["source"]
    assert second["slug"] == "github-2"
    third = (await api.post("/api/v1/sources", json={"name": "GitHub 动态"})).json()["source"]
    assert third["slug"] == "github-3"


async def test_slug_generation_falls_back_to_src_and_truncates(api):
    chinese = (await api.post("/api/v1/sources", json={"name": "邮箱验证码"})).json()["source"]
    assert chinese["slug"] == "src"
    second = (await api.post("/api/v1/sources", json={"name": "短信验证码"})).json()["source"]
    assert second["slug"] == "src-2"

    long_name = "abcdefghij" * 4  # exactly the 40-char name limit
    long_slug = (await api.post("/api/v1/sources", json={"name": long_name})).json()["source"]["slug"]
    assert len(long_slug) == 32
    assert long_slug == "abcdefghij" * 3 + "ab"


async def test_explicit_duplicate_slug_returns_409(api):
    assert (await api.post("/api/v1/sources", json={"name": "A", "slug": "dup"})).status_code == 201
    conflict = await api.post("/api/v1/sources", json={"name": "B", "slug": "dup"})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "validation_error"


async def test_create_source_validation_errors(api):
    bad_payloads = [
        {"name": ""},
        {"name": "x" * 41},
        {"name": "ok", "icon": "123456789"},
        {"name": "ok", "color": "blue"},
        {"name": "ok", "color": "#12345G"},
        {"name": "ok", "slug": "Bad Slug"},
        {"name": "ok", "slug": "-leading"},
        {"name": "ok", "default_priority": 6},
        {"name": "ok", "default_priority": "extreme"},
        {},
    ]
    for payload in bad_payloads:
        resp = await api.post("/api/v1/sources", json=payload)
        assert resp.status_code == 422, (payload, resp.text)
        assert resp.json()["error"]["code"] == "validation_error"


async def test_priority_names_and_ints_are_normalised(api):
    expected = {"min": 1, "low": 2, "default": 3, "high": 4, "urgent": 5}
    for name, number in expected.items():
        resp = await api.post("/api/v1/sources", json={"name": f"n-{name}", "default_priority": name})
        assert resp.status_code == 201
        assert resp.json()["source"]["default_priority"] == number
    resp = await api.post("/api/v1/sources", json={"name": "int-prio", "default_priority": 2})
    assert resp.json()["source"]["default_priority"] == 2


async def test_get_source_by_id_and_404(api):
    created = (await api.post("/api/v1/sources", json={"name": "详情", "slug": "detail"})).json()["source"]
    resp = await api.get(f"/api/v1/sources/{created['id']}")
    assert resp.status_code == 200
    assert resp.json() == created
    missing = await api.get("/api/v1/sources/999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_patch_only_updates_provided_fields(api):
    created = (await api.post("/api/v1/sources", json={"name": "原名", "slug": "patchme", "icon": "📧", "color": "#112233", "default_priority": 2})).json()["source"]

    resp = await api.patch(f"/api/v1/sources/{created['id']}", json={"name": "新名字"})
    assert resp.status_code == 200
    updated = resp.json()
    assert updated["name"] == "新名字"
    assert updated["slug"] == created["slug"]
    assert updated["icon"] == "📧"
    assert updated["color"] == "#112233"
    assert updated["default_priority"] == 2
    assert updated["enabled"] is True

    resp = await api.patch(
        f"/api/v1/sources/{created['id']}",
        json={"enabled": False, "default_priority": "urgent", "color": "#AABBCC"},
    )
    assert resp.status_code == 200
    updated = resp.json()
    assert updated["enabled"] is False
    assert updated["default_priority"] == 5
    assert updated["color"] == "#AABBCC"
    assert updated["name"] == "新名字"

    bad = await api.patch(f"/api/v1/sources/{created['id']}", json={"color": "nope"})
    assert bad.status_code == 422
    missing = await api.patch("/api/v1/sources/999", json={"name": "x"})
    assert missing.status_code == 404


async def test_rotate_token_invalidates_old_token(api, client, make_source):
    created = await make_source(name="轮换", slug="rotate")
    old_token = created.token

    rotated = await api.post(f"/api/v1/sources/{created.id}/rotate-token")
    assert rotated.status_code == 200
    data = rotated.json()
    assert data["token"].startswith("uns_")
    assert data["token"] != old_token
    assert data["token_prefix"] == data["token"][:10]

    old_ping = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {old_token}"})
    assert old_ping.status_code == 401
    new_ping = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {data['token']}"})
    assert new_ping.status_code == 200

    source = (await api.get(f"/api/v1/sources/{created.id}")).json()
    assert source["token_prefix"] == data["token"][:10]


async def test_delete_source_cascades_messages(api, push, make_source):
    keep = await make_source(name="保留", slug="keep")
    doomed = await make_source(name="删除", slug="doomed")
    await push(keep.token, {"title": "保留消息"}, expected=201)
    await push(doomed.token, {"title": "删除消息"}, expected=201)

    resp = await api.delete(f"/api/v1/sources/{doomed.id}")
    assert resp.status_code == 204
    assert (await api.get(f"/api/v1/sources/{doomed.id}")).status_code == 404

    listing = (await api.get("/api/v1/messages")).json()
    titles = [item["title"] for item in listing["items"]]
    assert titles == ["保留消息"]

    missing = await api.delete("/api/v1/sources/999")
    assert missing.status_code == 404
