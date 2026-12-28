"""Push via long-lived API key: default source, explicit source, headers, last_used_at."""

from __future__ import annotations

from app.security import API_KEY_PREFIX


async def _create_key(api, name: str = "推送 Key") -> str:
    resp = await api.post("/api/v1/api-keys", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["key"]


async def test_push_with_api_key_creates_default_source(api, client, app):
    key = await _create_key(api)
    await app.state.source_limiter.reset_all()
    resp = await client.post(
        "/api/v1/notify",
        json={"title": "首次推送"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201, resp.text

    sources = (await api.get("/api/v1/sources")).json()["items"]
    api_sources = [s for s in sources if s["slug"] == "api"]
    assert len(api_sources) == 1
    default = api_sources[0]
    assert default["name"] == "API 推送"
    assert default["icon"] == "🔑"
    assert default["color"] == "#FF6900"
    assert default["enabled"] is True

    # repeated pushes do not create another default source
    await app.state.source_limiter.reset_all()
    again = await client.post(
        "/api/v1/notify",
        json={"title": "第二次"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert again.status_code == 201
    sources = (await api.get("/api/v1/sources")).json()["items"]
    assert len([s for s in sources if s["slug"] == "api"]) == 1


async def test_push_with_explicit_source(api, client, make_source, app):
    created = await make_source(name="GitHub", slug="github")
    key = await _create_key(api)
    await app.state.source_limiter.reset_all()
    resp = await client.post(
        "/api/v1/notify",
        json={"title": "部署完成", "source": "github"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201, resp.text
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["source"]["slug"] == "github"


async def test_push_unknown_source_is_422(api, client, app):
    key = await _create_key(api)
    await app.state.source_limiter.reset_all()
    resp = await client.post(
        "/api/v1/notify",
        json={"title": "x", "source": "does-not-exist"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"]["field"] == "source"
    assert body["error"]["details"]["source"] == "does-not-exist"


async def test_push_disabled_source_is_403(api, client, make_source, app):
    created = await make_source(name="停用", slug="disabled-api")
    assert (await api.patch(f"/api/v1/sources/{created.id}", json={"enabled": False})).status_code == 200
    key = await _create_key(api)
    await app.state.source_limiter.reset_all()
    resp = await client.post(
        "/api/v1/notify",
        json={"title": "x", "source": "disabled-api"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


async def test_x_api_key_header_is_accepted(api, client, app):
    key = await _create_key(api)
    await app.state.source_limiter.reset_all()
    ping = await client.get("/api/v1/notify/ping", headers={"X-API-Key": key})
    assert ping.status_code == 200
    assert ping.json()["ok"] is True

    await app.state.source_limiter.reset_all()
    pushed = await client.post(
        "/api/v1/notify",
        json={"title": "via header"},
        headers={"X-API-Key": key},
    )
    assert pushed.status_code == 201


async def test_missing_and_bad_credentials_are_401(client, make_source, app):
    await app.state.source_limiter.reset_all()
    assert (await client.post("/api/v1/notify", json={"title": "x"})).status_code == 401

    bad_tokens = [
        "unk_not-a-real-key",
        "uns_not-a-real-token",
        "xyz_random",
        "Bearer",
    ]
    for token in bad_tokens:
        await app.state.source_limiter.reset_all()
        resp = await client.post(
            "/api/v1/notify",
            json={"title": "x"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401, token

    # source token still behaves as before
    created = await make_source()
    await app.state.source_limiter.reset_all()
    ok = await client.post(
        "/api/v1/notify",
        json={"title": "ok"},
        headers={"Authorization": f"Bearer {created.token}"},
    )
    assert ok.status_code == 201


async def test_last_used_at_stamped_on_success_not_failure(api, client, app):
    key = await _create_key(api)
    listing = (await api.get("/api/v1/api-keys")).json()["items"]
    assert listing[0]["last_used_at"] is None

    await app.state.source_limiter.reset_all()
    ok = await client.post(
        "/api/v1/notify",
        json={"title": "成功"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert ok.status_code == 201
    listing = (await api.get("/api/v1/api-keys")).json()["items"]
    stamped = listing[0]["last_used_at"]
    assert stamped is not None

    # a failing push (422) must not touch last_used_at
    await app.state.source_limiter.reset_all()
    bad = await client.post(
        "/api/v1/notify",
        json={"title": "", "body": "   "},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert bad.status_code == 422
    listing = (await api.get("/api/v1/api-keys")).json()["items"]
    assert listing[0]["last_used_at"] == stamped


async def test_source_token_push_ignores_source_field(api, client, make_source, app):
    created = await make_source(name="邮箱", slug="mail")
    await app.state.source_limiter.reset_all()
    resp = await client.post(
        "/api/v1/notify",
        json={"title": "来自 token", "source": "api"},
        headers={"Authorization": f"Bearer {created.token}"},
    )
    assert resp.status_code == 201
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()
    assert detail["source"]["slug"] == "mail"


async def test_ping_api_key_returns_default_source(api, client, app):
    key = await _create_key(api)
    ping = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {key}"})
    assert ping.status_code == 200
    body = ping.json()
    assert body["ok"] is True
    assert body["source"]["slug"] == "api"


async def test_ntfy_rejects_api_key(api, client, make_source, app):
    await make_source(name="ntfy", slug="ntfy-topic")
    key = await _create_key(api)
    await app.state.source_limiter.reset_all()
    resp = await client.post(
        "/api/v1/ntfy/ntfy-topic",
        content=b"hello",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"
