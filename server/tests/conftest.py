"""Shared fixtures: temp SQLite app, HTTP clients, admin session, source/message helpers."""

from __future__ import annotations

from typing import Any, NamedTuple

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "testpass123"
RATE_LIMIT_PER_MIN = 3
MAX_BODY_BYTES = 2048


class CreatedSource(NamedTuple):
    source: dict[str, Any]
    token: str

    @property
    def id(self) -> int:
        return int(self.source["id"])


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Small limits so rate limiting and body-size checks are easy to trigger."""
    return Settings(
        data_dir=str(tmp_path),
        admin_password=ADMIN_PASSWORD,
        rate_limit_per_min=RATE_LIMIT_PER_MIN,
        max_body_bytes=MAX_BODY_BYTES,
    )


@pytest_asyncio.fixture
async def app(settings: Settings):
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest_asyncio.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def session_token(client) -> str:
    resp = await client.post(
        "/api/v1/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


@pytest_asyncio.fixture
async def api(app, session_token: str):
    transport = httpx.ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {session_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver", headers=headers
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def make_source(api):
    async def _make(name: str = "测试来源", slug: str | None = None, **extra: Any) -> CreatedSource:
        payload: dict[str, Any] = {"name": name}
        if slug is not None:
            payload["slug"] = slug
        payload.update(extra)
        resp = await api.post("/api/v1/sources", json=payload)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        return CreatedSource(data["source"], data["token"])

    return _make


@pytest_asyncio.fixture
async def ntfy(app, client):
    """POST to the ntfy endpoint with a clean rate-limit window before each call."""

    async def _post(
        topic: str,
        token: str,
        *,
        content: bytes | str = b"",
        headers: dict[str, Any] | None = None,
        content_type: str | None = None,
    ):
        await app.state.source_limiter.reset_all()
        merged: dict[str, Any] = {"Authorization": f"Bearer {token}"}
        if content_type:
            merged["Content-Type"] = content_type
        if headers:
            merged.update(headers)
        return await client.post(f"/api/v1/ntfy/{topic}", content=content, headers=merged)

    return _post


@pytest_asyncio.fixture
async def push(app, client):
    """Push via ``/api/v1/notify`` with a clean rate-limit window before each call.

    Rate-limit tests call ``client.post`` directly instead of using this helper.
    """

    async def _push(
        token: str,
        payload: dict[str, Any],
        expected: int | None = None,
        headers: dict[str, str] | None = None,
    ):
        await app.state.source_limiter.reset_all()
        request_headers = {"Authorization": f"Bearer {token}"}
        if headers:
            request_headers.update(headers)
        resp = await client.post("/api/v1/notify", json=payload, headers=request_headers)
        if expected is not None:
            assert resp.status_code == expected, resp.text
        return resp

    return _push
