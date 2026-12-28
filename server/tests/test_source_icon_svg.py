"""Source CRUD for the optional ``icon_svg`` field (create / update / clear / validation 422)."""

from __future__ import annotations

VALID_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 108">'
    '<rect x="2" y="2" width="104" height="104" rx="25" fill="#FF6900"/>'
    '<path d="M39 76 V34 L69 74 V32" fill="none" stroke="#FFFFFF" stroke-width="12"/>'
    '<circle cx="82" cy="27" r="7" fill="#FFFFFF"/></svg>'
)

BAD_SVGS = [
    '<svg><script>alert(1)</script></svg>',
    '<svg><rect onclick="alert(1)"/></svg>',
    '<svg><image href="https://evil.example/x.png"/></svg>',
    '<svg><rect href="https://evil.example/x"/></svg>',
    "<svg><!DOCTYPE html></svg>",
    "<div></div>",
    "<svg><circle cx='5' cy='5' r='2'/><svg>",
    "<svg></svg>" + "x" * 4096,
]


async def test_create_source_with_icon_svg(api):
    resp = await api.post("/api/v1/sources", json={"name": "SVG 来源", "slug": "svg-src", "icon_svg": VALID_SVG})
    assert resp.status_code == 201, resp.text
    source = resp.json()["source"]
    assert source["icon_svg"] is not None
    assert 'xmlns="http://www.w3.org/2000/svg"' in source["icon_svg"]
    assert "M39 76 V34" in source["icon_svg"]
    assert source["icon"] == "📣"

    listed = (await api.get("/api/v1/sources")).json()["items"]
    assert listed[0] == source

    detail = (await api.get(f"/api/v1/sources/{source['id']}")).json()
    assert detail == source


async def test_source_without_icon_svg_is_null(api, make_source):
    created = await make_source(name="无 SVG", slug="no-svg")
    assert created.source["icon_svg"] is None


async def test_patch_sets_icon_svg(api, make_source):
    created = await make_source(name="更新 SVG", slug="patch-svg")
    resp = await api.patch(f"/api/v1/sources/{created.id}", json={"icon_svg": VALID_SVG})
    assert resp.status_code == 200, resp.text
    icon_svg = resp.json()["icon_svg"]
    assert icon_svg is not None
    assert 'xmlns="http://www.w3.org/2000/svg"' in icon_svg

    detail = (await api.get(f"/api/v1/sources/{created.id}")).json()
    assert detail["icon_svg"] == icon_svg


async def test_patch_empty_string_and_null_clear_icon_svg(api, make_source):
    created = await make_source(name="清空 SVG", slug="clear-svg", icon_svg=VALID_SVG)
    assert created.source["icon_svg"] is not None

    resp = await api.patch(f"/api/v1/sources/{created.id}", json={"icon_svg": ""})
    assert resp.status_code == 200, resp.text
    assert resp.json()["icon_svg"] is None

    # re-set, then clear with explicit null
    await api.patch(f"/api/v1/sources/{created.id}", json={"icon_svg": VALID_SVG})
    resp = await api.patch(f"/api/v1/sources/{created.id}", json={"icon_svg": None})
    assert resp.status_code == 200, resp.text
    assert resp.json()["icon_svg"] is None


async def test_patch_omitted_icon_svg_keeps_previous(api, make_source):
    created = await make_source(name="保留 SVG", slug="keep-svg", icon_svg=VALID_SVG)
    resp = await api.patch(f"/api/v1/sources/{created.id}", json={"name": "改名"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "改名"
    assert resp.json()["icon_svg"] == created.source["icon_svg"]


async def test_invalid_icon_svg_create_returns_422_with_field(api):
    for bad in BAD_SVGS:
        resp = await api.post("/api/v1/sources", json={"name": "坏 SVG", "icon_svg": bad})
        assert resp.status_code == 422, (bad, resp.text)
        body = resp.json()["error"]
        assert body["code"] == "validation_error"
        assert body["details"]["field"] == "icon_svg"


async def test_invalid_icon_svg_patch_returns_422_with_field(api, make_source):
    created = await make_source(name="坏 SVG 改", slug="bad-patch")
    for bad in BAD_SVGS:
        resp = await api.patch(f"/api/v1/sources/{created.id}", json={"icon_svg": bad})
        assert resp.status_code == 422, (bad, resp.text)
        body = resp.json()["error"]
        assert body["code"] == "validation_error"
        assert body["details"]["field"] == "icon_svg"
