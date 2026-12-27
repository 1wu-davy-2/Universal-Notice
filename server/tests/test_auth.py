"""Auth, session, pairing, password, health and misc unit tests."""

from __future__ import annotations

import os
import re

import httpx

from app.config import Settings
from app.main import create_app
from app.security import (
    generate_session_token,
    generate_source_token,
    hash_password,
    hash_token,
    new_ulid,
    token_prefix,
    verify_password,
)

TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


async def _login(client, password: str = "testpass123") -> str:
    resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


# --------------------------------------------------------------------------- misc / system


async def test_healthz(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "1.1.0"
    assert TIME_RE.fullmatch(body["time"])


async def test_root_reports_console_not_built(client):
    resp = await client.get("/")
    assert resp.status_code == 200
    assert resp.json() == {"name": "Universal Notice", "version": "1.1.0", "message": "console not built"}


async def test_api_responses_carry_nosniff_and_error_shape(client):
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.headers.get("x-content-type-options") == "nosniff"
    body = resp.json()
    assert body["error"]["code"] == "unauthorized"
    assert isinstance(body["error"]["message"], str)


async def test_unknown_api_route_uses_error_format(client):
    resp = await client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


async def test_cors_headers_present(client):
    resp = await client.get("/healthz", headers={"Origin": "http://example.com"})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "*"


# --------------------------------------------------------------------------- login / session


async def test_login_returns_token_and_user(client):
    resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "testpass123"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["token"].startswith("un_")
    assert len(data["token"]) == 3 + 43
    assert data["user"] == {"id": 1, "username": "admin"}


async def test_login_wrong_credentials_are_uniform_401(client):
    for payload in (
        {"username": "admin", "password": "wrong-password"},
        {"username": "nobody", "password": "testpass123"},
    ):
        resp = await client.post("/api/v1/auth/login", json=payload)
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "unauthorized"


async def test_login_rate_limited_after_five_failures(client):
    for _ in range(5):
        resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "bad"})
        assert resp.status_code == 401
    resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "testpass123"})
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "rate_limited"
    assert int(resp.headers["retry-after"]) >= 1


async def test_me_requires_valid_session(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    bad = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer un_" + "x" * 43})
    assert bad.status_code == 401


async def test_me_returns_user_and_server_info(client):
    token = await _login(client)
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {
        "id": 1,
        "username": "admin",
        "server_version": "1.1.0",
        "ws_path": "/api/v1/ws",
    }


async def test_source_token_cannot_access_session_endpoints(client, make_source):
    created = await make_source()
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {created.token}"})
    assert resp.status_code == 401


async def test_logout_revokes_only_current_session(client):
    token1 = await _login(client)
    token2 = await _login(client)
    headers = {"Authorization": f"Bearer {token1}"}
    resp = await client.post("/api/v1/auth/logout", headers=headers)
    assert resp.status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token2}"})
    ).status_code == 200


async def test_logout_requires_session(client):
    assert (await client.post("/api/v1/auth/logout")).status_code == 401


# --------------------------------------------------------------------------- password


async def test_change_password_validations_and_session_revocation(client):
    token1 = await _login(client)
    token2 = await _login(client)
    headers1 = {"Authorization": f"Bearer {token1}"}

    wrong_old = await client.post(
        "/api/v1/auth/password",
        json={"old_password": "nope", "new_password": "newpassword1"},
        headers=headers1,
    )
    assert wrong_old.status_code == 422
    assert wrong_old.json()["error"]["code"] == "validation_error"

    too_short = await client.post(
        "/api/v1/auth/password",
        json={"old_password": "testpass123", "new_password": "short"},
        headers=headers1,
    )
    assert too_short.status_code == 422
    assert too_short.json()["error"]["code"] == "validation_error"

    ok = await client.post(
        "/api/v1/auth/password",
        json={"old_password": "testpass123", "new_password": "brand-new-pass"},
        headers=headers1,
    )
    assert ok.status_code == 204

    # current session survives, the other one is revoked
    assert (await client.get("/api/v1/auth/me", headers=headers1)).status_code == 200
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token2}"})
    ).status_code == 401

    old_login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "testpass123"})
    assert old_login.status_code == 401
    new_login = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "brand-new-pass"}
    )
    assert new_login.status_code == 200


# --------------------------------------------------------------------------- pairing


async def test_pairing_code_format_and_pair_flow(client, app):
    token = await _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.post("/api/v1/auth/pairing-code", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert re.fullmatch(r"[0-9]{6}", data["code"])
    assert TIME_RE.fullmatch(data["expires_at"])

    pair = await client.post("/api/v1/auth/pair", json={"code": data["code"], "device_name": "Xiaomi 14"})
    assert pair.status_code == 200, pair.text
    pair_data = pair.json()
    assert pair_data["token"].startswith("un_")
    assert pair_data["user"] == {"id": 1, "username": "admin"}

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {pair_data['token']}"})
    assert me.status_code == 200

    row = await app.state.db.fetchone("SELECT device_name FROM sessions ORDER BY id DESC LIMIT 1")
    assert row["device_name"] == "Xiaomi 14"

    # one-time code: second use fails with pairing_invalid
    reuse = await client.post("/api/v1/auth/pair", json={"code": data["code"]})
    assert reuse.status_code == 400
    assert reuse.json()["error"]["code"] == "pairing_invalid"


async def test_pairing_code_requires_session(client):
    resp = await client.post("/api/v1/auth/pairing-code")
    assert resp.status_code == 401


async def test_pair_wrong_code_is_invalid(client):
    token = await _login(client)
    resp = await client.post("/api/v1/auth/pairing-code", headers={"Authorization": f"Bearer {token}"})
    code = resp.json()["code"]
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    bad = await client.post("/api/v1/auth/pair", json={"code": wrong})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "pairing_invalid"


async def test_pair_bad_code_format_is_validation_error(client):
    resp = await client.post("/api/v1/auth/pair", json={"code": "12ab"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


async def test_pair_expired_code_returns_410(client, app):
    token = await _login(client)
    resp = await client.post("/api/v1/auth/pairing-code", headers={"Authorization": f"Bearer {token}"})
    code = resp.json()["code"]
    await app.state.db.execute("UPDATE pairing_codes SET expires_at = ?", ("2000-01-01T00:00:00Z",))
    expired = await client.post("/api/v1/auth/pair", json={"code": code})
    assert expired.status_code == 410
    assert expired.json()["error"]["code"] == "pairing_expired"


async def test_pairing_code_invalidated_after_five_wrong_attempts(client):
    token = await _login(client)
    resp = await client.post("/api/v1/auth/pairing-code", headers={"Authorization": f"Bearer {token}"})
    code = resp.json()["code"]
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    for _ in range(5):
        attempt = await client.post("/api/v1/auth/pair", json={"code": wrong})
        assert attempt.status_code == 400
    final = await client.post("/api/v1/auth/pair", json={"code": code})
    assert final.status_code == 400
    assert final.json()["error"]["code"] == "pairing_invalid"


async def test_new_pairing_code_overrides_previous(client):
    token = await _login(client)
    headers = {"Authorization": f"Bearer {token}"}
    first = (await client.post("/api/v1/auth/pairing-code", headers=headers)).json()["code"]
    second = first
    for _ in range(4):
        second = (await client.post("/api/v1/auth/pairing-code", headers=headers)).json()["code"]
        if second != first:
            break
    assert second != first
    old = await client.post("/api/v1/auth/pair", json={"code": first})
    assert old.status_code == 400
    new = await client.post("/api/v1/auth/pair", json={"code": second})
    assert new.status_code == 200


# --------------------------------------------------------------------------- settings / static


def test_settings_from_env_defaults_and_overrides(monkeypatch):
    for name in (
        "UNOTIFY_DATA_DIR",
        "UNOTIFY_DB_PATH",
        "UNOTIFY_ADMIN_USERNAME",
        "UNOTIFY_ADMIN_PASSWORD",
        "UNOTIFY_RETENTION_DAYS",
        "UNOTIFY_MAX_BODY_BYTES",
        "UNOTIFY_RATE_LIMIT_PER_MIN",
        "UNOTIFY_PAIRING_TTL_SECONDS",
        "UNOTIFY_WS_PING_SECONDS",
        "UNOTIFY_STATIC_DIR",
        "UNOTIFY_CORS_ORIGINS",
        "UNOTIFY_PUBLIC_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    defaults = Settings.from_env()
    assert defaults.data_dir == "./data"
    assert defaults.db_path == os.path.join("./data", "unotify.db")
    assert defaults.admin_username == "admin"
    assert defaults.admin_password == ""
    assert defaults.retention_days == 30
    assert defaults.max_body_bytes == 65536
    assert defaults.rate_limit_per_min == 60
    assert defaults.pairing_ttl_seconds == 300
    assert defaults.ws_ping_seconds == 25
    assert defaults.static_dir == "app/static"
    assert defaults.cors_origin_list == ["*"]

    monkeypatch.setenv("UNOTIFY_DATA_DIR", "/srv/unotify")
    monkeypatch.setenv("UNOTIFY_ADMIN_USERNAME", "root")
    monkeypatch.setenv("UNOTIFY_ADMIN_PASSWORD", "pw-from-env")
    monkeypatch.setenv("UNOTIFY_RETENTION_DAYS", "0")
    monkeypatch.setenv("UNOTIFY_MAX_BODY_BYTES", "1024")
    monkeypatch.setenv("UNOTIFY_RATE_LIMIT_PER_MIN", "7")
    monkeypatch.setenv("UNOTIFY_PAIRING_TTL_SECONDS", "60")
    monkeypatch.setenv("UNOTIFY_WS_PING_SECONDS", "10")
    monkeypatch.setenv("UNOTIFY_STATIC_DIR", "/opt/console")
    monkeypatch.setenv("UNOTIFY_CORS_ORIGINS", "https://a.example, https://b.example")
    monkeypatch.setenv("UNOTIFY_PUBLIC_BASE_URL", "https://notice.example")
    custom = Settings.from_env()
    assert custom.data_dir == "/srv/unotify"
    assert custom.db_path == os.path.join("/srv/unotify", "unotify.db")
    assert custom.admin_username == "root"
    assert custom.admin_password == "pw-from-env"
    assert custom.retention_days == 0
    assert custom.max_body_bytes == 1024
    assert custom.rate_limit_per_min == 7
    assert custom.pairing_ttl_seconds == 60
    assert custom.ws_ping_seconds == 10
    assert custom.static_dir == "/opt/console"
    assert custom.cors_origin_list == ["https://a.example", "https://b.example"]
    assert custom.public_base_url == "https://notice.example"

    monkeypatch.setenv("UNOTIFY_DB_PATH", "/custom/place.db")
    assert Settings.from_env().db_path == "/custom/place.db"


async def test_static_console_serves_spa_and_assets(tmp_path):
    static_dir = tmp_path / "static"
    (static_dir / "assets").mkdir(parents=True)
    (static_dir / "index.html").write_text("<!doctype html><div id=root>console</div>", encoding="utf-8")
    (static_dir / "assets" / "app.js").write_text("console.log('console-asset')", encoding="utf-8")

    settings = Settings(
        data_dir=str(tmp_path / "data"),
        admin_password="testpass123",
        static_dir=str(static_dir),
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            root = await ac.get("/")
            assert root.status_code == 200
            assert "text/html" in root.headers["content-type"]
            assert "id=root" in root.text

            spa_route = await ac.get("/sources")
            assert spa_route.status_code == 200
            assert "id=root" in spa_route.text

            asset = await ac.get("/assets/app.js")
            assert asset.status_code == 200
            assert "console-asset" in asset.text

            api_missing = await ac.get("/api/v1/not-a-route")
            assert api_missing.status_code == 404
            assert api_missing.json()["error"]["code"] == "not_found"

            health = await ac.get("/healthz")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"


# --------------------------------------------------------------------------- security helpers


def test_ulid_shape_uniqueness_and_monotonicity():
    ids = [new_ulid() for _ in range(200)]
    assert all(len(value) == 26 for value in ids)
    assert all(re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", value) for value in ids)
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids)


def test_password_hash_format_and_verification():
    stored = hash_password("s3cret-password")
    parts = stored.split("$")
    assert len(parts) == 4
    assert parts[0] == "pbkdf2_sha256"
    assert parts[1] == "200000"
    assert verify_password("s3cret-password", stored)
    assert not verify_password("s3cret-password!", stored)
    assert not verify_password("anything", "not-a-hash")
    # fresh salt each time
    assert hash_password("s3cret-password") != stored


def test_token_helpers():
    session_token = generate_session_token()
    source_token = generate_source_token()
    assert session_token.startswith("un_") and len(session_token) == 46
    assert source_token.startswith("uns_") and len(source_token) == 47
    assert hash_token(session_token) == hash_token(session_token)
    assert len(hash_token(session_token)) == 64
    assert token_prefix(source_token) == source_token[:10]
    assert len(token_prefix(source_token)) == 10
