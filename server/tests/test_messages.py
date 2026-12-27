"""``/api/v1/messages*``: pagination, filters, search escaping, read state, delete."""

from __future__ import annotations

import pytest


@pytest.fixture
async def seeded(push, make_source):
    """Two sources with 3 + 2 messages (seq 1..5)."""
    src_a = await make_source(name="来源A", slug="src-a")
    src_b = await make_source(name="来源B", slug="src-b")
    pushed = []
    for token, payload in (
        (src_a.token, {"title": "A1", "body": "alpha one"}),
        (src_a.token, {"title": "A2", "body": "alpha two"}),
        (src_b.token, {"title": "B1", "body": "beta one"}),
        (src_a.token, {"title": "A3", "body": "gamma three"}),
        (src_b.token, {"title": "B2", "body": "beta two"}),
    ):
        resp = await push(token, payload, expected=201)
        pushed.append(resp.json())
    return {"a": src_a, "b": src_b, "messages": pushed}


async def test_messages_require_session(client):
    assert (await client.get("/api/v1/messages")).status_code == 401
    assert (await client.get("/api/v1/messages/whatever")).status_code == 401
    assert (await client.post("/api/v1/messages/read-all")).status_code == 401
    assert (await client.post("/api/v1/messages/whatever/read")).status_code == 401
    assert (await client.delete("/api/v1/messages/whatever")).status_code == 401


async def test_default_list_is_seq_desc_with_latest_seq(api, seeded):
    resp = await api.get("/api/v1/messages")
    assert resp.status_code == 200
    body = resp.json()
    assert [item["seq"] for item in body["items"]] == [5, 4, 3, 2, 1]
    assert body["has_more"] is False
    assert body["latest_seq"] == 5
    assert [item["title"] for item in body["items"]] == ["B2", "A3", "B1", "A2", "A1"]


async def test_limit_and_before_seq_pagination(api, seeded):
    first = (await api.get("/api/v1/messages", params={"limit": 2})).json()
    assert [item["seq"] for item in first["items"]] == [5, 4]
    assert first["has_more"] is True
    assert first["latest_seq"] == 5

    second = (await api.get("/api/v1/messages", params={"limit": 2, "before_seq": 4})).json()
    assert [item["seq"] for item in second["items"]] == [3, 2]
    assert second["has_more"] is True

    third = (await api.get("/api/v1/messages", params={"limit": 2, "before_seq": 2})).json()
    assert [item["seq"] for item in third["items"]] == [1]
    assert third["has_more"] is False

    everything = (await api.get("/api/v1/messages", params={"limit": 100})).json()
    assert len(everything["items"]) == 5
    assert everything["has_more"] is False


async def test_limit_out_of_range_is_validation_error(api, seeded):
    for value in (0, -1, 101):
        resp = await api.get("/api/v1/messages", params={"limit": value})
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "validation_error"


async def test_after_seq_returns_ascending_and_ignores_before_seq(api, seeded):
    body = (await api.get("/api/v1/messages", params={"after_seq": 2})).json()
    assert [item["seq"] for item in body["items"]] == [3, 4, 5]
    assert body["has_more"] is False
    assert body["latest_seq"] == 5

    with_before = (await api.get("/api/v1/messages", params={"after_seq": 2, "before_seq": 4})).json()
    assert [item["seq"] for item in with_before["items"]] == [3, 4, 5]

    limited = (await api.get("/api/v1/messages", params={"after_seq": 2, "limit": 2})).json()
    assert [item["seq"] for item in limited["items"]] == [3, 4]
    assert limited["has_more"] is True

    from_zero = (await api.get("/api/v1/messages", params={"after_seq": 0})).json()
    assert [item["seq"] for item in from_zero["items"]] == [1, 2, 3, 4, 5]

    empty = (await api.get("/api/v1/messages", params={"after_seq": 5})).json()
    assert empty["items"] == []
    assert empty["has_more"] is False


async def test_source_filter(api, seeded):
    body = (await api.get("/api/v1/messages", params={"source_id": seeded["a"].id})).json()
    assert [item["seq"] for item in body["items"]] == [4, 2, 1]
    assert all(item["source"]["id"] == seeded["a"].id for item in body["items"])

    combined = (await api.get("/api/v1/messages", params={"source_id": seeded["b"].id, "limit": 1})).json()
    assert [item["seq"] for item in combined["items"]] == [5]
    assert combined["has_more"] is True

    nothing = (await api.get("/api/v1/messages", params={"source_id": 999})).json()
    assert nothing["items"] == []
    assert nothing["latest_seq"] == 5


async def test_unread_filter_and_invalid_value(api, seeded):
    target = seeded["messages"][2]  # seq 3
    assert (await api.post(f"/api/v1/messages/{target['id']}/read")).status_code == 200

    unread = (await api.get("/api/v1/messages", params={"unread": 1})).json()
    assert [item["seq"] for item in unread["items"]] == [5, 4, 2, 1]
    assert all(item["read_at"] is None for item in unread["items"])

    all_messages = (await api.get("/api/v1/messages", params={"unread": 0})).json()
    assert len(all_messages["items"]) == 5

    bad = await api.get("/api/v1/messages", params={"unread": 2})
    assert bad.status_code == 422

    combined = (await api.get("/api/v1/messages", params={"unread": 1, "source_id": seeded["a"].id})).json()
    assert [item["seq"] for item in combined["items"]] == [4, 2, 1]


async def test_q_search_matches_title_and_body_and_escapes_wildcards(api, push, seeded, make_source):
    by_title = (await api.get("/api/v1/messages", params={"q": "A2"})).json()
    assert [item["seq"] for item in by_title["items"]] == [2]

    by_body = (await api.get("/api/v1/messages", params={"q": "beta"})).json()
    assert [item["seq"] for item in by_body["items"]] == [5, 3]

    case_insensitive = (await api.get("/api/v1/messages", params={"q": "GAMMA"})).json()
    assert [item["seq"] for item in case_insensitive["items"]] == [4]

    extra = await make_source(name="通配符", slug="wildcards")
    await push(extra.token, {"title": "100% done"}, expected=201)  # seq 6
    await push(extra.token, {"title": "100X done"}, expected=201)  # seq 7
    await push(extra.token, {"title": "a_b token"}, expected=201)  # seq 8
    await push(extra.token, {"title": "axb token"}, expected=201)  # seq 9

    percent = (await api.get("/api/v1/messages", params={"q": "100%"})).json()
    assert [item["seq"] for item in percent["items"]] == [6]

    underscore = (await api.get("/api/v1/messages", params={"q": "a_b"})).json()
    assert [item["seq"] for item in underscore["items"]] == [8]

    # plain wildcard characters must not act as wildcards
    star_like = (await api.get("/api/v1/messages", params={"q": "%"})).json()
    assert [item["seq"] for item in star_like["items"]] == [6]

    too_long = await api.get("/api/v1/messages", params={"q": "x" * 65})
    assert too_long.status_code == 422


async def test_get_message_detail_and_404(api, seeded):
    target = seeded["messages"][0]
    resp = await api.get(f"/api/v1/messages/{target['id']}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["id"] == target["id"]
    assert detail["title"] == "A1"
    assert detail["body"] == "alpha one"
    assert detail["source"]["slug"] == "src-a"
    assert isinstance(detail["tags"], list)
    assert isinstance(detail["actions"], list)

    missing = await api.get("/api/v1/messages/01NOTAREALULID000000000000")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_read_is_idempotent_and_unread_resets(api, seeded):
    target = seeded["messages"][0]

    first = await api.post(f"/api/v1/messages/{target['id']}/read")
    assert first.status_code == 200
    read_at = first.json()["read_at"]
    assert read_at is not None
    assert first.json()["id"] == target["id"]

    second = await api.post(f"/api/v1/messages/{target['id']}/read")
    assert second.status_code == 200
    assert second.json()["read_at"] == read_at

    detail = (await api.get(f"/api/v1/messages/{target['id']}")).json()
    assert detail["read_at"] == read_at

    unread = await api.post(f"/api/v1/messages/{target['id']}/unread")
    assert unread.status_code == 200
    assert unread.json() == {"id": target["id"], "read_at": None}
    again = await api.post(f"/api/v1/messages/{target['id']}/unread")
    assert again.status_code == 200
    assert again.json()["read_at"] is None
    assert (await api.get(f"/api/v1/messages/{target['id']}")).json()["read_at"] is None

    for path in ("read", "unread"):
        missing = await api.post(f"/api/v1/messages/01NOTAREALULID000000000000/{path}")
        assert missing.status_code == 404


async def test_read_all_with_and_without_source(api, seeded):
    scoped = await api.post("/api/v1/messages/read-all", json={"source_id": seeded["b"].id})
    assert scoped.status_code == 200
    assert scoped.json() == {"updated": 2}

    everything = await api.get("/api/v1/messages")
    read_map = {item["seq"]: item["read_at"] for item in everything.json()["items"]}
    assert read_map[5] is not None and read_map[3] is not None
    assert read_map[1] is None and read_map[2] is None and read_map[4] is None

    rest = await api.post("/api/v1/messages/read-all")  # no body at all
    assert rest.status_code == 200
    assert rest.json() == {"updated": 3}

    nothing_left = await api.post("/api/v1/messages/read-all", json={})
    assert nothing_left.status_code == 200
    assert nothing_left.json() == {"updated": 0}

    unread = (await api.get("/api/v1/messages", params={"unread": 1})).json()
    assert unread["items"] == []


async def test_delete_message_and_404(api, seeded):
    target = seeded["messages"][1]
    resp = await api.delete(f"/api/v1/messages/{target['id']}")
    assert resp.status_code == 204
    assert (await api.get(f"/api/v1/messages/{target['id']}")).status_code == 404

    listing = (await api.get("/api/v1/messages")).json()
    assert [item["seq"] for item in listing["items"]] == [5, 4, 3, 1]
    # latest_seq reflects the remaining max, not the deleted row
    assert listing["latest_seq"] == 5

    again = await api.delete(f"/api/v1/messages/{target['id']}")
    assert again.status_code == 404
    assert again.json()["error"]["code"] == "not_found"


async def test_reading_one_message_does_not_touch_others(api, seeded):
    target = seeded["messages"][3]  # seq 4
    await api.post(f"/api/v1/messages/{target['id']}/read")
    listing = (await api.get("/api/v1/messages", params={"unread": 1})).json()
    assert [item["seq"] for item in listing["items"]] == [5, 3, 2, 1]
    scoped = (await api.get("/api/v1/messages")).json()
    reads = {item["seq"]: item["read_at"] is not None for item in scoped["items"]}
    assert reads == {5: False, 4: True, 3: False, 2: False, 1: False}
