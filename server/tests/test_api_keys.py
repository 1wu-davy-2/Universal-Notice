"""API Key management routes: session auth, CRUD, rotate, revoke, validation."""

from __future__ import annotations

import re

import httpx

from app.security import API_KEY_PREFIX


async def test_list_api_keys_requires_session(api, client, make_source):
    # anonymous
    assert (await client.get("/api/v1/api-keys")).status_code == 401
    # source token and api key cannot access session routes either
    created = await make_source()
    assert (
        await client.get("/api/v1/api-keys", headers={"Authorization": f"Bearer {created.token}"})
    ).status_code == 401
    key = (await api.post("/api/v1/api-keys", json={"name": "受限"})).json()["key"]
    assert (
        await client.get("/api/v1/api-keys", headers={"Authorization": f"Bearer {key}"})
    ).status_code == 401
    assert (
        await client.get("/api/v1/messages", headers={"Authorization": f"Bearer {key}"})
    ).status_code == 401


async def test_create_and_list_api_key(api, client):
    resp = await api.post("/api/v1/api-keys", json={"name": "CI 机器人"})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["key"].startswith(API_KEY_PREFIX)
    assert len(body["key"]) == 4 + 43
    item = body["api_key"]
    assert item["name"] == "CI 机器人"
    assert re.fullmatch(r"unk_.{6}", item["key_prefix"])
    assert item["last_used_at"] is None
    assert item["created_at"]
    # plaintext is never echoed back by the list endpoint
    listing = (await api.get("/api/v1/api-keys")).json()
    assert len(listing["items"]) == 1
    assert listing["items"][0]["key_prefix"] == item["key_prefix"]
    assert "key" not in listing["items"][0]

    # a second key keeps the first entry
    second = (await api.post("/api/v1/api-keys", json={"name": "另一个"})).json()["api_key"]
    listing = (await api.get("/api/v1/api-keys")).json()
    assert {row["id"] for row in listing["items"]} == {item["id"], second["id"]}


async def test_create_name_validation_422(api):
    for bad in ("", "   ", "x" * 41):
        resp = await api.post("/api/v1/api-keys", json={"name": bad})
        assert resp.status_code == 422, (bad, resp.text)
        assert resp.json()["error"]["code"] == "validation_error"


async def _create_key(api, name: str = "轮换") -> dict:
    return (await api.post("/api/v1/api-keys", json={"name": name})).json()


async def test_rotate_replaces_key_and_resets_last_used(api, client, app):
    created = await _create_key(api)
    key_id = created["api_key"]["id"]
    old_key = created["key"]

    rotate = await api.post(f"/api/v1/api-keys/{key_id}/rotate")
    assert rotate.status_code == 200, rotate.text
    rotated = rotate.json()
    new_key = rotated["key"]
    assert new_key.startswith(API_KEY_PREFIX)
    assert new_key != old_key
    assert rotated["api_key"]["last_used_at"] is None

    # old key is rejected, new key works
    await app.state.source_limiter.reset_all()
    old_ping = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {old_key}"})
    assert old_ping.status_code == 401
    await app.state.source_limiter.reset_all()
    new_ping = await client.get("/api/v1/notify/ping", headers={"Authorization": f"Bearer {new_key}"})
    assert new_ping.status_code == 200
    assert new_ping.json()["ok"] is True

    listing = (await api.get("/api/v1/api-keys")).json()
    assert listing["items"][0]["last_used_at"] is None  # ping does not stamp last_used_at


async def test_rotate_unknown_and_revoked_return_404(api, client):
    created = await _create_key(api)
    key_id = created["api_key"]["id"]

    assert (await api.post("/api/v1/api-keys/999999/rotate")).status_code == 404

    revoked = await api.delete(f"/api/v1/api-keys/{key_id}")
    assert revoked.status_code == 204
    assert (await api.post(f"/api/v1/api-keys/{key_id}/rotate")).status_code == 404


async def test_revoke_key_hides_it_and_blocks_pushing(api, client, app):
    created = await _create_key(api)
    key_id = created["api_key"]["id"]
    key = created["key"]

    resp = await api.delete(f"/api/v1/api-keys/{key_id}")
    assert resp.status_code == 204
    listing = (await api.get("/api/v1/api-keys")).json()
    assert listing["items"] == []

    # second delete -> 404
    assert (await api.delete(f"/api/v1/api-keys/{key_id}")).status_code == 404

    # revoked key can no longer push
    await app.state.source_limiter.reset_all()
    blocked = await client.post(
        "/api/v1/notify",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert blocked.status_code == 401

    # other keys are unaffected
    other = await _create_key(api, "另一把")
    await app.state.source_limiter.reset_all()
    ok = await client.post(
        "/api/v1/notify",
        json={"title": "y"},
        headers={"Authorization": f"Bearer {other['key']}"},
    )
    assert ok.status_code == 201
