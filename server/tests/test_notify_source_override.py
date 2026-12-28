"""Push-level source overrides: source_name / source_icon_svg / source_color (uns_ & unk_)."""

from __future__ import annotations

from starlette.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.svg import validate_icon_svg

VALID_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 108">'
    '<rect x="2" y="2" width="104" height="104" rx="25" fill="#FF6900"/>'
    '<path d="M39 76 V34 L69 74 V32" fill="none" stroke="#FFFFFF" stroke-width="12"/>'
    '<circle cx="82" cy="27" r="7" fill="#FFFFFF"/></svg>'
)
# The server stores the re-serialized, namespace-normalized form.
EXPECTED_SVG = validate_icon_svg(VALID_SVG)

OVERRIDE = {"source_name": "部署机器人", "source_icon_svg": VALID_SVG, "source_color": "#2563EB"}


async def test_override_merges_into_message_and_sources_table_unchanged(api, push, make_source):
    created = await make_source(name="邮箱验证码", slug="mail", icon="📧", color="#3B82F6")
    resp = await push(created.token, {"title": "部署完成", **OVERRIDE}, expected=201)
    detail = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()

    source = detail["source"]
    assert source["id"] == created.id
    assert source["slug"] == "mail"
    assert source["name"] == "部署机器人"
    assert source["icon"] == "📧"  # emoji always comes from the owning source
    assert source["icon_svg"] == EXPECTED_SVG
    assert source["color"] == "#2563EB"

    # the sources table itself is untouched
    listed = (await api.get("/api/v1/sources")).json()["items"][0]
    assert listed["name"] == "邮箱验证码"
    assert listed["icon"] == "📧"
    assert listed["icon_svg"] is None
    assert listed["color"] == "#3B82F6"

    listing = (await api.get("/api/v1/messages")).json()["items"][0]
    assert listing["source"] == source


async def test_partial_overrides_fall_back_to_source_values(api, push, make_source):
    created = await make_source(name="原来源", slug="partial", icon="📧", color="#3B82F6")

    # only name
    resp = await push(created.token, {"title": "仅名称", "source_name": "临时名"}, expected=201)
    source = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()["source"]
    assert source["name"] == "临时名"
    assert source["icon_svg"] is None
    assert source["color"] == "#3B82F6"
    assert source["icon"] == "📧"

    # only svg
    resp = await push(created.token, {"title": "仅 SVG", "source_icon_svg": VALID_SVG}, expected=201)
    source = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()["source"]
    assert source["name"] == "原来源"
    assert source["icon_svg"] == EXPECTED_SVG
    assert source["color"] == "#3B82F6"

    # only color
    resp = await push(created.token, {"title": "仅颜色", "source_color": "#7C3AED"}, expected=201)
    source = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()["source"]
    assert source["name"] == "原来源"
    assert source["icon_svg"] is None
    assert source["color"] == "#7C3AED"


async def test_api_key_push_also_applies_override(api, client, make_source, app):
    created = await make_source(name="GitHub", slug="github")
    key = (await api.post("/api/v1/api-keys", json={"name": "推送 Key"})).json()["key"]
    await app.state.source_limiter.reset_all()

    resp = await client.post(
        "/api/v1/notify",
        json={"title": "部署完成", "source": "github", **OVERRIDE},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201, resp.text
    source = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()["source"]
    assert source["slug"] == "github"
    assert source["name"] == "部署机器人"
    assert source["icon_svg"] == EXPECTED_SVG
    assert source["color"] == "#2563EB"


async def test_dedup_keeps_previous_overrides_when_absent(api, push, make_source):
    created = await make_source(name="去重覆盖", slug="dedup-override")
    first = (
        await push(
            created.token,
            {"title": "一", "dedup_key": "k", "source_name": "旧名", "source_color": "#111111", "source_icon_svg": VALID_SVG},
            expected=201,
        )
    ).json()

    # second push without overrides: COALESCE keeps the previous values
    second = (await push(created.token, {"title": "二", "dedup_key": "k"}, expected=200)).json()
    assert second["id"] == first["id"]
    source = (await api.get(f"/api/v1/messages/{first['id']}")).json()["source"]
    assert source["name"] == "旧名"
    assert source["color"] == "#111111"
    assert source["icon_svg"] == EXPECTED_SVG

    # third push with new overrides: replaced
    third = (
        await push(
            created.token,
            {"title": "三", "dedup_key": "k", "source_name": "新名", "source_color": "#222222"},
            expected=200,
        )
    ).json()
    assert third["id"] == first["id"]
    source = (await api.get(f"/api/v1/messages/{first['id']}")).json()["source"]
    assert source["name"] == "新名"
    assert source["color"] == "#222222"
    # svg was not re-sent, so the previous svg stays
    assert source["icon_svg"] == EXPECTED_SVG


async def test_bad_override_validation_returns_422_with_field(api, push, make_source):
    created = await make_source(name="校验覆盖", slug="bad-override")

    bad_svg = '<svg><script>alert(1)</script></svg>'
    resp = await push(created.token, {"title": "x", "source_icon_svg": bad_svg})
    assert resp.status_code == 422, resp.text
    body = resp.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"]["field"] == "source_icon_svg"

    resp = await push(created.token, {"title": "x", "source_color": "#12345G"})
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["details"]["field"] == "source_color"

    resp = await push(created.token, {"title": "x", "source_name": "长" * 41})
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["details"]["field"] == "source_name"


async def test_blank_overrides_are_treated_as_none(api, push, make_source):
    created = await make_source(name="空白覆盖", slug="blank-override")
    resp = await push(
        created.token,
        {"title": "x", "source_name": "   ", "source_icon_svg": "  ", "source_color": ""},
        expected=201,
    )
    source = (await api.get(f"/api/v1/messages/{resp.json()['id']}")).json()["source"]
    assert source["name"] == "空白覆盖"
    assert source["icon_svg"] is None
    assert source["color"] == "#3B82F6"


def test_ws_frame_carries_push_override(tmp_path):
    client = TestClient(
        create_app(
            Settings(
                data_dir=str(tmp_path),
                admin_password="testpass123",
                rate_limit_per_min=50,
                max_body_bytes=4096,
            )
        )
    )
    with client:
        token = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "testpass123"}
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        created = client.post(
            "/api/v1/sources", json={"name": "邮件", "slug": "mail"}, headers=headers
        ).json()
        source_token = created["token"]

        with client.websocket_connect("/api/v1/ws", headers=headers) as ws:
            ws.receive_json()  # hello
            ws.receive_json()  # sync_complete

            resp = client.post(
                "/api/v1/notify",
                json={"title": "推送", **OVERRIDE},
                headers={"Authorization": f"Bearer {source_token}"},
            )
            assert resp.status_code == 201, resp.text
            frame = ws.receive_json()
            assert frame["type"] == "message"
            source = frame["data"]["source"]
            assert source["slug"] == "mail"
            assert source["name"] == "部署机器人"
            assert source["icon_svg"] == EXPECTED_SVG
            assert source["color"] == "#2563EB"
