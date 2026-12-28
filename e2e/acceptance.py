#!/usr/bin/env python3
"""万能通知 Universal Notice · 独立黑盒验收脚本（MainAgent 所有，不依赖 server 内部代码）

用法（先用 server 的 venv 起好服务，端口任意）：
    server\\.venv\\Scripts\\python.exe e2e\\acceptance.py --base http://127.0.0.1:18080 --password acceptpass123

依赖：Python 3.11+ 标准库；WebSocket 用 `websockets`（server 的 uvicorn[standard] 已自带）。
覆盖：契约 docs/02 与 contracts/ws-protocol.md 的每一条对外行为；任何一项 FAIL 退出码为 1。
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)

BASE = "http://127.0.0.1:18080"
WS_BASE = "ws://127.0.0.1:18080"
ADMIN = "admin"
PASSWORD = "acceptpass123"
VERBOSE = False

RESULTS: list[tuple[bool, str, str]] = []


def check(name: str, cond: bool, detail: str = "") -> bool:
    RESULTS.append((bool(cond), name, detail))
    mark = "PASS" if cond else "FAIL"
    line = f"[{mark}] {name}" + (f"  -- {detail}" if (detail and (not cond or VERBOSE)) else "")
    print(line)
    return bool(cond)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def http(method: str, path: str, body=None, token: str | None = None, headers: dict | None = None,
         expect_json: bool = True):
    """返回 (status, json_or_text, headers)。"""
    url = BASE + path
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", "replace")
            payload = None
            if text and expect_json:
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    payload = text
            return resp.status, payload, dict(resp.headers)
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        try:
            payload = json.loads(text)
        except Exception:
            payload = text
        return e.code, payload, dict(e.headers)
    except Exception as e:  # noqa: BLE001
        return 0, {"client_error": repr(e)}, {}


def err_code(payload) -> str:
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        return str(payload["error"].get("code", ""))
    return ""


def raw_http(method: str, path: str, headers: dict[str, str], body: bytes = b""):
    """原始 socket 发请求：Header 按 UTF-8 字节发送（urllib 只允许 latin-1，发不了中文 Header）。

    ntfy 客户端就是这么发中文 Title/Actions 的，用来独立验证服务端的 latin-1→utf-8 还原。
    """
    import socket
    from urllib.parse import urlsplit

    u = urlsplit(BASE)
    host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    lines = [f"{method} {path} HTTP/1.1", f"Host: {u.netloc}", "Connection: close", f"Content-Length: {len(body)}"]
    for k, v in headers.items():
        lines.append(f"{k}: {v}")
    req = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + body
    sock = socket.create_connection((host, port), timeout=20)
    if u.scheme == "https":
        import ssl

        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    try:
        sock.sendall(req)
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    finally:
        sock.close()
    data = b"".join(chunks)
    head, _, rest = data.partition(b"\r\n\r\n")
    status = int(head.split(b"\r\n", 1)[0].split(b" ")[1])
    if b"transfer-encoding: chunked" in head.lower():
        out, buf = b"", rest
        while buf:
            size_line, _, buf = buf.partition(b"\r\n")
            size = int(size_line.split(b";")[0], 16)
            if size == 0:
                break
            out += buf[:size]
            buf = buf[size + 2:]
        rest = out
    try:
        payload = json.loads(rest.decode("utf-8"))
    except Exception:
        payload = rest.decode("utf-8", "replace")
    return status, payload


def ws_connect(token: str | None, since_seq: int = 0, via_query: bool = False):
    from websockets.sync.client import connect as ws_connect_sync  # 延迟导入，缺库时只影响 WS 段

    url = f"{WS_BASE}/api/v1/ws?since_seq={since_seq}"
    kwargs = {"open_timeout": 10, "close_timeout": 3}
    if token and via_query:
        url += f"&token={token}"
    elif token:
        kwargs["additional_headers"] = {"Authorization": f"Bearer {token}"}
    try:
        return ws_connect_sync(url, **kwargs)
    except TypeError:
        # 旧版 websockets 用 extra_headers
        if token and not via_query:
            kwargs.pop("additional_headers", None)
            kwargs["extra_headers"] = {"Authorization": f"Bearer {token}"}
        return ws_connect_sync(url, **kwargs)


def ws_recv_until(ws, predicate, timeout: float = 6.0):
    """读取帧直到 predicate(frame) 为真；返回 (frame, error_str)。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            frame = json.loads(ws.recv(timeout=max(0.1, deadline - time.time())))
        except TimeoutError:
            return None, "timeout"
        except Exception as e:  # noqa: BLE001
            return None, repr(e)
        if predicate(frame):
            return frame, ""
    return None, "timeout"


def main() -> int:
    global BASE, WS_BASE, ADMIN, PASSWORD, VERBOSE
    ap = argparse.ArgumentParser(description="Universal Notice 独立黑盒验收")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--admin", default=ADMIN)
    ap.add_argument("--password", default=PASSWORD)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")
    WS_BASE = BASE.replace("https://", "wss://").replace("http://", "ws://")
    ADMIN, PASSWORD, VERBOSE = args.admin, args.password, args.verbose

    suffix = secrets.token_hex(2)
    slug = f"accept-{suffix}"

    # ---------- 0. 健康检查 ----------
    section("0. 健康检查")
    st, j, h = http("GET", "/healthz")
    check("GET /healthz -> 200 ok", st == 200 and isinstance(j, dict) and j.get("status") == "ok", f"{st} {j}")
    check("healthz 带 version/time", isinstance(j, dict) and j.get("version") and j.get("time"), str(j))
    check("healthz version=1.4.0", isinstance(j, dict) and j.get("version") == "1.4.0", str(j))

    # ---------- 1. 登录 / 会话 ----------
    section("1. 登录与会话")
    st, j, _ = http("POST", "/api/v1/auth/login", {"username": ADMIN, "password": "wrong-password"})
    check("错误密码登录 -> 401 unauthorized", st == 401 and err_code(j) == "unauthorized", f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/auth/login", {"username": ADMIN, "password": PASSWORD})
    token = j.get("token") if isinstance(j, dict) else None
    check("正确登录 -> 200 + un_ Token", st == 200 and isinstance(token, str) and token.startswith("un_"), f"{st} {type(j)}")
    st, j, h = http("GET", "/api/v1/auth/me", token=token)
    check("GET /auth/me -> 用户名一致 + ws_path", st == 200 and j.get("username") == ADMIN and j.get("ws_path") == "/api/v1/ws", f"{st} {j}")
    check("/api/* 响应带 X-Content-Type-Options=nosniff", (h.get("X-Content-Type-Options") or h.get("x-content-type-options")) == "nosniff", str(h))
    st, j, _ = http("GET", "/api/v1/sources")
    check("无 Token 访问 /sources -> 401", st == 401 and err_code(j) == "unauthorized", f"{st} {j}")

    # ---------- 2. 配对码 ----------
    section("2. 配对码")
    st, j, _ = http("POST", "/api/v1/auth/pairing-code", token=token)
    code = j.get("code") if isinstance(j, dict) else None
    check("生成 6 位配对码", st == 200 and isinstance(code, str) and len(code) == 6 and code.isdigit() and j.get("expires_at"), f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/auth/pair", {"code": "000000" if code != "000000" else "111111", "device_name": "pytest-dev"})
    check("错误配对码 -> 400 pairing_invalid", st in (400, 401) and err_code(j) == "pairing_invalid", f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/auth/pair", {"code": code, "device_name": "accept-device"})
    token2 = j.get("token") if isinstance(j, dict) else None
    check("正确配对码 -> 200 + 新 Token", st == 200 and isinstance(token2, str) and token2.startswith("un_"), f"{st} {j}")
    st, j, _ = http("GET", "/api/v1/auth/me", token=token2)
    check("配对得到的 Token 可用", st == 200 and j.get("username") == ADMIN, f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/auth/pair", {"code": code, "device_name": "reuse"})
    check("配对码一次性（复用 -> 400 pairing_invalid）", st in (400, 401) and err_code(j) == "pairing_invalid", f"{st} {j}")

    # ---------- 3. 来源管理 ----------
    section("3. 来源管理")
    st, j, _ = http("POST", "/api/v1/sources", {"name": "验收来源", "slug": slug, "icon": "🧪", "color": "#22C55E", "default_priority": "high"}, token=token)
    src = j.get("source") if isinstance(j, dict) else None
    src_tok = j.get("token") if isinstance(j, dict) else None
    src_id = src.get("id") if isinstance(src, dict) else None
    check("创建来源 -> 201 + 明文 Token 一次 + priority 归一化=4",
          st == 201 and isinstance(src_tok, str) and src_tok.startswith("uns_") and src.get("default_priority") == 4,
          f"{st} {j if not isinstance(j, dict) else list(j.keys())}")
    st, j, _ = http("POST", "/api/v1/sources", {"name": "重复", "slug": slug}, token=token)
    check("重复 slug -> 409", st == 409, f"{st} {j}")
    st, j, _ = http("GET", "/api/v1/sources", token=token)
    items = j.get("items", []) if isinstance(j, dict) else []
    mine = next((s for s in items if s.get("slug") == slug), None)
    check("来源列表含新来源、无明文 token 字段、token_prefix 一致",
          bool(mine) and "token" not in mine and mine.get("token_prefix") == src_tok[:10],
          f"mine={mine}")
    st, j, _ = http("PATCH", f"/api/v1/sources/{src_id}", {"name": "验收来源-改", "default_priority": "low"}, token=token)
    check("PATCH 来源：改名 + priority=2", st == 200 and j.get("name") == "验收来源-改" and j.get("default_priority") == 2, f"{st} {j}")
    st, j, _ = http("POST", f"/api/v1/sources/{src_id}/rotate-token", token=token)
    new_tok = j.get("token") if isinstance(j, dict) else None
    check("轮换 Token -> 200 + 新 Token", st == 200 and isinstance(new_tok, str) and new_tok.startswith("uns_") and new_tok != src_tok, f"{st} {j}")
    st, j, _ = http("GET", "/api/v1/notify/ping", token=src_tok)
    check("旧来源 Token 失效 -> 401", st == 401, f"{st} {j}")
    st, j, _ = http("GET", "/api/v1/notify/ping", token=new_tok)
    check("新来源 Token 有效 -> ok=true", st == 200 and j.get("ok") is True and j.get("source", {}).get("slug") == slug, f"{st} {j}")
    src_tok = new_tok
    http("PATCH", f"/api/v1/sources/{src_id}", {"enabled": False}, token=token)
    st, j, _ = http("POST", "/api/v1/notify", {"title": "停用测试", "body": "x"}, token=src_tok)
    check("停用来源推送 -> 403", st == 403, f"{st} {j}")
    http("PATCH", f"/api/v1/sources/{src_id}", {"enabled": True}, token=token)
    st, j, _ = http("POST", "/api/v1/sources", {"name": "待删除来源", "slug": f"del-{suffix}"}, token=token)
    del_id = (j.get("source") or {}).get("id") if isinstance(j, dict) else None
    st, _, _ = http("DELETE", f"/api/v1/sources/{del_id}", token=token)
    st2, j2, _ = http("GET", f"/api/v1/sources/{del_id}", token=token)
    check("删除来源 -> 204 且再查 404", st == 204 and st2 == 404, f"{st} {st2} {j2}")

    # ---------- 4. 推送 /api/v1/notify ----------
    section("4. 推送 /api/v1/notify")
    t0 = f"文本测试-{suffix}"
    st, j, _ = http("POST", "/api/v1/notify", {"title": t0, "body": "hello world", "format": "text"}, token=src_tok)
    check("文本推送 -> 201 updated=false + ULID(26) + seq", st == 201 and j.get("updated") is False and len(j.get("id", "")) == 26 and isinstance(j.get("seq"), int), f"{st} {j}")
    text_id, text_seq = j.get("id"), j.get("seq")

    code_val = "482913"
    st, j, _ = http("POST", "/api/v1/notify", {
        "title": "GitHub 验证码", "body": "您的验证码是 **482913**，10 分钟内有效。", "format": "markdown",
        "priority": "high", "tags": ["验证码", "github"], "code": code_val,
        "ttl_seconds": 600, "click_url": "https://example.com/login",
    }, token=src_tok)
    md_id, md_seq = j.get("id"), j.get("seq")
    check("Markdown+code 推送 -> 201", st == 201, f"{st} {j}")
    st, msg, _ = http("GET", f"/api/v1/messages/{md_id}", token=token)
    acts = msg.get("actions") if isinstance(msg, dict) else None
    check("消息字段：format/priority/tags/click_url/expires_at",
          st == 200 and msg.get("format") == "markdown" and msg.get("priority") == 4 and msg.get("tags") == ["验证码", "github"]
          and msg.get("click_url") == "https://example.com/login" and msg.get("expires_at") and msg.get("code") == code_val,
          json.dumps(msg, ensure_ascii=False)[:300])
    check("code 自动生成 copy 动作", isinstance(acts, list) and len(acts) == 1 and acts[0].get("type") == "copy" and acts[0].get("value") == code_val, str(acts))
    check("Message.source 内嵌对象", isinstance(msg.get("source"), dict) and msg["source"].get("slug") == slug and msg["source"].get("icon") == "🧪", str(msg.get("source")))

    st, j, _ = http("POST", "/api/v1/notify", {
        "title": "HTML 清洗测试", "format": "html",
        "body": '<p onclick="x()">hi <b>ok</b></p><script>alert(1)</script><a href="javascript:alert(1)">bad</a><a href="https://example.com">good</a>',
    }, token=src_tok)
    html_id = j.get("id")
    st, msg, _ = http("GET", f"/api/v1/messages/{html_id}", token=token)
    hb = msg.get("body", "") if isinstance(msg, dict) else ""
    check("HTML 白名单清洗：去 script/onclick/javascript:，留 <b> 与 https 链接",
          st == 200 and "<b>ok</b>" in hb and "script" not in hb.lower() and "onclick" not in hb.lower() and "javascript:" not in hb.lower() and "https://example.com" in hb,
          hb[:200])

    st, j, _ = http("POST", "/api/v1/notify", {"title": "   ", "body": ""}, token=src_tok)
    check("title/body 全空 -> 422 validation_error", st == 422 and err_code(j) == "validation_error", f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "format": "pdf"}, token=src_tok)
    check("非法 format -> 422", st == 422, f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "actions": [{"type": "copy", "label": "a", "value": "b"}, {"type": "open", "label": "o", "value": "javascript:alert(1)"}]}, token=src_tok)
    check("open 动作非 http(s) -> 422", st == 422, f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/notify", {"title": "超大", "body": "a" * 70000}, token=src_tok)
    check("正文超 64KB -> 413 payload_too_large", st == 413 and err_code(j) == "payload_too_large", f"{st} {j}")

    # 默认优先级（来源 default_priority=low=2）
    st, j, _ = http("POST", "/api/v1/notify", {"title": f"默认优先级-{suffix}", "body": "p"}, token=src_tok)
    st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
    check("省略 priority 用来源 default_priority=2", st == 201 and msg.get("priority") == 2, f"{st} {msg.get('priority') if isinstance(msg, dict) else msg}")

    # dedup
    dk = f"dedup-{suffix}"
    st, j1, _ = http("POST", "/api/v1/notify", {"title": "告警开始", "body": "v1", "dedup_key": dk, "priority": "high"}, token=src_tok)
    did, dseq = j1.get("id"), j1.get("seq")
    check("dedup 首次 -> 201 updated=false", st == 201 and j1.get("updated") is False, f"{st} {j1}")
    http("POST", f"/api/v1/messages/{did}/read", token=token)
    st, j2, _ = http("POST", "/api/v1/notify", {"title": "告警更新", "body": "v2", "format": "markdown", "dedup_key": dk, "priority": "urgent"}, token=src_tok)
    check("dedup 再次 -> 200 updated=true 且 id/seq 不变", st == 200 and j2.get("updated") is True and j2.get("id") == did and j2.get("seq") == dseq, f"{st} {j2}")
    st, msg, _ = http("GET", f"/api/v1/messages/{did}", token=token)
    check("dedup 更新内容、priority=5、清空 read_at", st == 200 and msg.get("title") == "告警更新" and msg.get("priority") == 5 and msg.get("read_at") is None, json.dumps(msg, ensure_ascii=False)[:200])

    # ---------- 5. ntfy 兼容 ----------
    section("5. ntfy 兼容 /api/v1/ntfy/{topic}")
    st, j = raw_http("POST", f"/api/v1/ntfy/{slug}", {
        "Authorization": f"Bearer {src_tok}", "Content-Type": "text/plain; charset=utf-8",
        "Title": "ntfy 备份完成", "Priority": "urgent", "Tags": "white_check_mark,backup", "Markdown": "yes",
        "Click": "https://example.com/runs/1", "Actions": "copy, 复制验证码, 112233",
    }, "备份 **成功**，耗时 11 分钟".encode("utf-8"))
    check("ntfy Header 风格 -> 200 + ntfy 响应字段",
          st == 200 and isinstance(j, dict) and j.get("event") == "message" and j.get("topic") == slug and j.get("priority") == 5
          and "backup" in (j.get("tags") or []) and isinstance(j.get("time"), int) and j.get("title") == "ntfy 备份完成",
          f"{st} {j}")
    st, lst, _ = http("GET", "/api/v1/messages?limit=1", token=token)
    top = (lst.get("items") or [{}])[0] if isinstance(lst, dict) else {}
    nt_acts = top.get("actions") or []
    check("ntfy 消息已落库：format=markdown、click_url、copy action=112233",
          top.get("format") == "markdown" and top.get("click_url") == "https://example.com/runs/1"
          and any(a.get("type") == "copy" and a.get("value") == "112233" for a in nt_acts),
          json.dumps(top, ensure_ascii=False)[:300])
    st, j, _ = http("POST", f"/api/v1/ntfy/{slug}", body=json.dumps({"title": "ntfy-json", "message": "json body", "priority": 2, "tags": ["a"], "markdown": False}),
                    token=src_tok, headers={"Content-Type": "application/json"}, expect_json=True)
    check("ntfy JSON 发布 -> 200", st == 200 and isinstance(j, dict) and j.get("event") == "message" and j.get("title") == "ntfy-json", f"{st} {j}")
    st, lst, _ = http("GET", "/api/v1/messages?limit=1", token=token)
    top = (lst.get("items") or [{}])[0] if isinstance(lst, dict) else {}
    check("ntfy JSON 消息：priority=2、format=text", top.get("priority") == 2 and top.get("format") == "text" and top.get("body") == "json body", json.dumps(top, ensure_ascii=False)[:200])
    st, j, _ = http("POST", f"/api/v1/ntfy/no-such-topic-{suffix}", body="x", token=src_tok)
    check("ntfy 未知 topic -> 404", st == 404, f"{st} {j}")

    # ---------- 6. 消息查询 ----------
    section("6. 消息查询 / 已读 / 删除")
    st, lst, _ = http("GET", "/api/v1/messages?limit=3", token=token)
    its = lst.get("items", []) if isinstance(lst, dict) else []
    check("列表：默认 seq 倒序 + has_more + latest_seq",
          st == 200 and len(its) == 3 and its[0]["seq"] > its[1]["seq"] > its[2]["seq"] and lst.get("has_more") is True
          and lst.get("latest_seq", 0) >= its[0]["seq"],
          f"{st} n={len(its)}")
    st, lst2, _ = http("GET", f"/api/v1/messages?limit=3&before_seq={its[-1]['seq']}", token=token)
    its2 = lst2.get("items", []) if isinstance(lst2, dict) else []
    check("before_seq 翻页：全部更小且倒序", st == 200 and len(its2) >= 1 and all(x["seq"] < its[-1]["seq"] for x in its2) and its2[0]["seq"] > its2[-1]["seq"], f"{st} {[x['seq'] for x in its2]}")
    st, lst3, _ = http("GET", f"/api/v1/messages?after_seq={text_seq - 1}&limit=100", token=token)
    its3 = lst3.get("items", []) if isinstance(lst3, dict) else []
    seqs = [x["seq"] for x in its3]
    check("after_seq 补拉：升序且包含本次测试消息", st == 200 and seqs == sorted(seqs) and text_seq in seqs and md_seq in seqs, f"{st} n={len(seqs)}")
    st, lst4, _ = http("GET", f"/api/v1/messages?limit=100&source_id={src_id}", token=token)
    check("source_id 过滤：全部属于该来源", st == 200 and all(x["source"]["id"] == src_id for x in lst4.get("items", [])) and len(lst4.get("items", [])) >= 5, f"{st}")
    st, lst5, _ = http("GET", f"/api/v1/messages?limit=100&q={urllib.request.quote(t0)}", token=token)
    q_items = lst5.get("items", []) if isinstance(lst5, dict) else []
    check("q 搜索命中目标标题", st == 200 and any(x["id"] == text_id for x in q_items), f"{st} {[x['title'] for x in q_items][:5]}")
    # 先标已读一条，再验证 unread=1 过滤确实排除已读
    st, j, _ = http("POST", f"/api/v1/messages/{text_id}/read", token=token)
    check("标已读 -> read_at 非空", st == 200 and j.get("read_at"), f"{st} {j}")
    st, lst6, _ = http("GET", f"/api/v1/messages?after_seq={text_seq - 1}&limit=100&unread=1", token=token)
    unread_items = lst6.get("items", []) if isinstance(lst6, dict) else []
    unread_ids = [x["id"] for x in unread_items]
    check("unread=1 只返回未读且已读消息被排除",
          st == 200 and all(x.get("read_at") is None for x in unread_items) and text_id not in unread_ids and len(unread_items) >= 1,
          f"{st} n={len(unread_items)}")
    st, msg, _ = http("GET", f"/api/v1/messages/{text_id}", token=token)
    check("GET 单条：read_at 已持久化", st == 200 and msg.get("read_at"), f"{st}")
    st, j, _ = http("POST", f"/api/v1/messages/{text_id}/unread", token=token)
    check("标未读 -> read_at=null", st == 200 and j.get("read_at") is None, f"{st} {j}")
    st, j, _ = http("POST", "/api/v1/messages/read-all", {"source_id": src_id}, token=token)
    check("read-all -> updated >= 1", st == 200 and isinstance(j.get("updated"), int) and j.get("updated") >= 1, f"{st} {j}")
    st, j, _ = http("GET", f"/api/v1/messages/{text_id}", token=token)
    check("read-all 后消息已读", st == 200 and j.get("read_at"), f"{st}")

    # ---------- 7. WebSocket ----------
    section("7. WebSocket /api/v1/ws")
    try:
        ws = ws_connect(None, 0)
        closed_code = None
        try:
            ws.recv(timeout=3)
        except Exception as e:  # noqa: BLE001
            rc = getattr(e, "rcvd", None)
            closed_code = getattr(rc, "code", None) or getattr(ws, "close_code", None)
        finally:
            try:
                ws.close()
            except Exception:  # noqa: BLE001
                pass
        check("无 Token 连接被 close(4401)", closed_code == 4401, f"code={closed_code}")
    except Exception as e:  # noqa: BLE001
        check("无 Token 连接被 close(4401)", False, repr(e))

    try:
        ws = ws_connect(token, 0)
        hello = json.loads(ws.recv(timeout=5))
        check("hello 帧：server_version/latest_seq/ping_interval",
              hello.get("type") == "hello" and "latest_seq" in hello and hello.get("ping_interval") and hello.get("server_version"),
              str(hello)[:200])
        replay = []
        got_sync = False
        deadline = time.time() + 8
        while time.time() < deadline:
            f = json.loads(ws.recv(timeout=5))
            if f.get("type") == "message":
                replay.append(f["data"])
            elif f.get("type") == "sync_complete":
                got_sync = True
                break
        check("since_seq=0 回放历史消息 + sync_complete", got_sync and len(replay) >= 5 and replay[0]["seq"] < replay[-1]["seq"], f"n={len(replay)} sync={got_sync}")

        # 实时广播：message
        rt_title = f"实时广播-{suffix}"
        st, j, _ = http("POST", "/api/v1/notify", {"title": rt_title, "body": "realtime", "priority": "high"}, token=src_tok)
        rt_id, rt_seq = j.get("id"), j.get("seq")
        fr, err = ws_recv_until(ws, lambda x: x.get("type") == "message" and x.get("data", {}).get("id") == rt_id, timeout=6)
        check("实时收到 message 帧", fr is not None, err)

        # 实时广播：message_update（dedup）
        http("POST", "/api/v1/notify", {"title": rt_title + " v2", "body": "realtime2", "dedup_key": f"rt-{suffix}", "priority": "high"}, token=src_tok)
        # 上面第一次没带 dedup_key，这里再造一对 dedup 消息验证 update
        st, ja, _ = http("POST", "/api/v1/notify", {"title": "ws-dedup", "body": "1", "dedup_key": f"wsd-{suffix}"}, token=src_tok)
        _, __ = ws_recv_until(ws, lambda x: x.get("type") == "message" and x.get("data", {}).get("id") == ja.get("id"), timeout=6)
        http("POST", "/api/v1/notify", {"title": "ws-dedup v2", "body": "2", "dedup_key": f"wsd-{suffix}"}, token=src_tok)
        fr, err = ws_recv_until(ws, lambda x: x.get("type") == "message_update" and x.get("data", {}).get("id") == ja.get("id"), timeout=6)
        check("实时收到 message_update 帧（dedup）", fr is not None and fr["data"]["title"] == "ws-dedup v2", err)

        # 客户端 ping -> pong
        ws.send(json.dumps({"type": "ping", "t": 123456789}))
        fr, err = ws_recv_until(ws, lambda x: x.get("type") == "pong", timeout=5)
        check("客户端 ping -> pong 且回显 t", fr is not None and fr.get("data", {}).get("t") == 123456789, err)

        # 删除广播
        st, _, _ = http("DELETE", f"/api/v1/messages/{rt_id}", token=token)
        fr, err = ws_recv_until(ws, lambda x: x.get("type") == "message_delete" and x.get("data", {}).get("id") == rt_id, timeout=6)
        check("DELETE 消息广播 message_delete", st == 204 and fr is not None and fr["data"].get("seq") == rt_seq, err)
        st, j, _ = http("GET", f"/api/v1/messages/{rt_id}", token=token)
        check("删除后 GET -> 404", st == 404, f"{st}")
        ws.close()
    except Exception as e:  # noqa: BLE001
        check("WebSocket 段落异常", False, repr(e))

    # 回放 since_seq
    try:
        ws = ws_connect(token, rt_seq)
        hello = json.loads(ws.recv(timeout=5))
        got_sync = False
        saw_rt = False
        while True:
            f = json.loads(ws.recv(timeout=5))
            if f.get("type") == "message" and f["data"].get("id") == rt_id:
                saw_rt = True
            if f.get("type") == "sync_complete":
                got_sync = True
                break
        check("since_seq=rt_seq 回放：不再回放已删消息，正常 sync_complete", got_sync and not saw_rt, f"sync={got_sync} saw_deleted={saw_rt}")
        ws.close()
    except Exception as e:  # noqa: BLE001
        check("since_seq 回放", False, repr(e))

    # 查询 Token 方式（?token=）
    try:
        ws = ws_connect(token, 0, via_query=True)
        hello = json.loads(ws.recv(timeout=5))
        check("?token= 查询参数也能鉴权（调试兼容）", hello.get("type") == "hello", str(hello)[:120])
        ws.close()
    except Exception as e:  # noqa: BLE001
        check("?token= 查询参数也能鉴权（调试兼容）", False, repr(e))

    # ---------- 8. 登出 ----------
    section("8. 登出")
    st, _, _ = http("POST", "/api/v1/auth/logout", token=token2)
    st2, j2, _ = http("GET", "/api/v1/auth/me", token=token2)
    check("logout -> 204，旧 Token 再访问 -> 401", st == 204 and st2 == 401, f"{st} {st2}")

    # ---------- 9. v1.1：格式扩展 / 定时提醒 / 免打扰 ----------
    section("9. v1.1 新特性（image/auto 格式、定时提醒、免打扰时段、ntfy 定时）")
    from datetime import datetime, timedelta, timezone
    from urllib.parse import quote as _quote
    from zoneinfo import ZoneInfo

    def _parse_utc(text: str) -> datetime:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)

    try:
        # 9.1 format=image
        st, j, _ = http("POST", "/api/v1/notify", {"title": "图片通知", "body": "https://example.com/a.png", "format": "image"}, token=src_tok)
        img_id = j.get("id") if isinstance(j, dict) else None
        check("format=image 合法 http(s) URL -> 201 且返回 notify_at", st == 201 and isinstance(j.get("notify_at"), str), f"{st} {j}")
        st2, msg, _ = http("GET", f"/api/v1/messages/{img_id}", token=token)
        check("image 消息落库 format=image + notified_at 非空", st2 == 200 and msg.get("format") == "image" and msg.get("notified_at"), f"{st2} {str(msg)[:160]}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "图片通知", "body": "ftp://example.com/a.png", "format": "image"}, token=src_tok)
        check("format=image 非 http(s) -> 422 validation_error", st == 422 and err_code(j) == "validation_error", f"{st} {j}")
        long_url = "https://example.com/" + "a" * 2100
        st, j, _ = http("POST", "/api/v1/notify", {"title": "图片通知", "body": long_url, "format": "image"}, token=src_tok)
        check("format=image URL 超 2048 -> 422", st == 422, f"{st}")

        # 9.2 format=auto
        st, j, _ = http("POST", "/api/v1/notify", {
            "title": f"auto-html-{suffix}",
            "body": '<p onclick="x()">hi <b>there</b></p><script>alert(1)</script>',
            "format": "auto",
        }, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        body = msg.get("body", "") if isinstance(msg, dict) else ""
        check("format=auto：HTML 片段 -> html 且已清洗", st == 201 and msg.get("format") == "html" and "<b>there</b>" in body and "script" not in body.lower() and "onclick" not in body.lower(), f"{st} {body[:120]}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"auto-md-{suffix}", "body": "# 标题\n\n- a\n- b\n\n**bold**", "format": "auto"}, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        check("format=auto：Markdown 特征 -> markdown", st == 201 and msg.get("format") == "markdown", f"{st} {msg.get('format') if isinstance(msg, dict) else msg}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"auto-text-{suffix}", "body": "plain text body", "format": "auto"}, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        check("format=auto：纯文本 -> text", st == 201 and msg.get("format") == "text", f"{st} {msg.get('format') if isinstance(msg, dict) else msg}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"auto-plain-{suffix}", "body": "just words", "format": "auto"}, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        check("format=auto 储值不再出现 auto", msg.get("format") in ("text", "markdown", "html"), str(msg.get("format")))

        # 9.3 settings / quiet hours API
        st, j, _ = http("GET", "/api/v1/settings", token=token)
        qh = j.get("quiet_hours") if isinstance(j, dict) else None
        check("GET /settings 默认 quiet_hours（23:00-09:30 / Asia/Shanghai / 关闭）",
              st == 200 and isinstance(qh, dict) and qh.get("enabled") is False and qh.get("start") == "23:00"
              and qh.get("end") == "09:30" and qh.get("timezone") == "Asia/Shanghai", f"{st} {j}")
        st, j, _ = http("PATCH", "/api/v1/settings", {"quiet_hours": {"start": "25:00"}}, token=token)
        check("PATCH settings 非法 HH:MM -> 422", st == 422 and err_code(j) == "validation_error", f"{st} {j}")
        st, j, _ = http("PATCH", "/api/v1/settings", {"quiet_hours": {"timezone": "Mars/Olympus"}}, token=token)
        check("PATCH settings 非法时区 -> 422", st == 422, f"{st} {j}")
        st, j, _ = http("GET", "/api/v1/settings")
        check("GET /settings 无 Token -> 401", st == 401, f"{st}")

        # 9.4 免打扰时段：把当前 Asia/Shanghai 时间包进 [now-30m, now+1h) 窗口
        tz_sh = ZoneInfo("Asia/Shanghai")
        now_sh = datetime.now(tz_sh)
        q_start = (now_sh - timedelta(minutes=30)).strftime("%H:%M")
        q_end = (now_sh + timedelta(minutes=59)).strftime("%H:%M")
        st, j, _ = http("PATCH", "/api/v1/settings", {"quiet_hours": {"enabled": True, "start": q_start, "end": q_end, "timezone": "Asia/Shanghai"}}, token=token)
        check("PATCH settings 开启 quiet_hours -> 返回生效值", st == 200 and j.get("quiet_hours", {}).get("enabled") is True and j["quiet_hours"].get("start") == q_start, f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"quiet-{suffix}", "body": "普通消息", "priority": 3}, token=src_tok)
        qid, qnotify = (j.get("id") if isinstance(j, dict) else None), (j.get("notify_at") if isinstance(j, dict) else None)
        quiet_ok = False
        try:
            quiet_ok = _parse_utc(qnotify) > datetime.now(timezone.utc) + timedelta(minutes=10)
        except Exception:
            quiet_ok = False
        check("免打扰时段内普通消息 -> 延后到免打扰结束（notify_at 在未来）", st == 201 and quiet_ok, f"{st} notify_at={qnotify} now={datetime.now(timezone.utc).isoformat()}")
        st, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('quiet-' + suffix)}", token=token)
        check("被延后的定时消息默认列表不可见", st == 200 and all(x.get("id") != qid for x in lst.get("items", [])), f"{st} n={len(lst.get('items', [])) if isinstance(lst, dict) else 0}")
        st, lst, _ = http("GET", f"/api/v1/messages?limit=100&include_scheduled=1&q={_quote('quiet-' + suffix)}", token=token)
        found = [x for x in lst.get("items", []) if x.get("id") == qid] if isinstance(lst, dict) else []
        check("include_scheduled=1 可看到待提醒消息（notified_at=null）", st == 200 and len(found) == 1 and found[0].get("notified_at") is None, f"{st} {found[:1]}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"urgent-quiet-{suffix}", "body": "urgent", "priority": 5}, token=src_tok)
        urgent_id = j.get("id") if isinstance(j, dict) else None
        st2, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('urgent-quiet-' + suffix)}", token=token)
        check("priority=5 豁免免打扰：立即进入默认列表", st == 201 and st2 == 200 and any(x.get("id") == urgent_id for x in lst.get("items", [])), f"{st} {st2}")
        # 显式提醒不受免打扰改写：remind_time 指向未来一分钟仍按指定时刻
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"quiet-explicit-{suffix}", "body": "指定时间", "remind_after_seconds": 3}, token=src_tok)
        ex_id = j.get("id") if isinstance(j, dict) else None
        ex_ok = False
        try:
            ex_ok = _parse_utc(j["notify_at"]) < datetime.now(timezone.utc) + timedelta(minutes=5)
        except Exception:
            ex_ok = False
        check("显式 remind_after_seconds 不被免打扰改写（尊重调用方时间）", st == 201 and ex_ok, f"{st} {j.get('notify_at') if isinstance(j, dict) else j}")
        http("PATCH", "/api/v1/settings", {"quiet_hours": {"enabled": False}}, token=token)
        st, j, _ = http("GET", "/api/v1/settings", token=token)
        check("关闭 quiet_hours 后恢复 enabled=false", st == 200 and j.get("quiet_hours", {}).get("enabled") is False, f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"quiet-off-{suffix}", "body": "普通消息"}, token=src_tok)
        off_id = j.get("id") if isinstance(j, dict) else None
        st2, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('quiet-off-' + suffix)}", token=token)
        check("关闭免打扰后普通消息立即送达", st == 201 and st2 == 200 and any(x.get("id") == off_id for x in lst.get("items", [])), f"{st} {st2}")

        # 9.5 定时提醒：remind_after_seconds + scheduler + WS 广播 + latest_seq
        ws = ws_connect(token, 0)
        hello = json.loads(ws.recv(timeout=5))
        while True:
            f = json.loads(ws.recv(timeout=8))
            if f.get("type") == "sync_complete":
                break
        latest_before = hello.get("latest_seq", 0)
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"remind-{suffix}", "body": "after 2s", "remind_after_seconds": 2}, token=src_tok)
        rid, rseq = (j.get("id"), j.get("seq")) if isinstance(j, dict) else (None, None)
        check("remind_after_seconds=2 -> 201 且 notify_at 在未来", st == 201 and bool(j.get("notify_at")), f"{st} {j}")
        st, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('remind-' + suffix)}", token=token)
        check("定时消息到点前默认列表不可见", st == 200 and all(x.get("id") != rid for x in lst.get("items", [])), f"{st}")
        st, lst, _ = http("GET", "/api/v1/messages?limit=1", token=token)
        check("latest_seq 不计入未到点消息", st == 200 and isinstance(rseq, int) and lst.get("latest_seq", 0) < rseq, f"latest={lst.get('latest_seq')} rst={rseq}")
        fr, err = ws_recv_until(ws, lambda x: x.get("type") == "message" and x.get("data", {}).get("id") == rid, timeout=8)
        check("到点后调度器自动广播 message 帧（notified_at 非空）",
              fr is not None and fr["data"].get("notified_at") is not None and fr["data"].get("seq") == rseq,
              err or f"notified_at={fr['data'].get('notified_at') if fr else None}")
        ws.close()
        st, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('remind-' + suffix)}", token=token)
        found = [x for x in lst.get("items", []) if x.get("id") == rid]
        check("到点后默认列表可见且 notified_at 非空", st == 200 and len(found) == 1 and found[0].get("notified_at"), f"{st} {found[:1]}")
        st, lst, _ = http("GET", "/api/v1/messages?limit=1", token=token)
        check("到点后 latest_seq >= 该消息 seq", st == 200 and lst.get("latest_seq", 0) >= rseq, f"latest={lst.get('latest_seq')} rst={rseq}")

        # 9.6 remind_at / remind_time / 互斥 / 非法
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"past-{suffix}", "body": "x", "remind_at": "2020-01-01T00:00:00Z"}, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        check("remind_at 过去时间 -> 立即送达（notified_at=created_at）", st == 201 and st2 == 200 and msg.get("notified_at") == msg.get("created_at"), f"{st} {msg.get('notified_at') if isinstance(msg, dict) else msg}")
        future_iso = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"future-{suffix}", "body": "x", "remind_at": future_iso}, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        check("remind_at 未来时间 -> pending（notified_at=null）", st == 201 and st2 == 200 and msg.get("notified_at") is None and msg.get("notify_at") == future_iso, f"{st} {msg.get('notify_at') if isinstance(msg, dict) else msg}")
        next_hhmm = (datetime.now(tz_sh) + timedelta(minutes=2)).strftime("%H:%M")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"at-hhmm-{suffix}", "body": "x", "remind_time": next_hhmm}, token=src_tok)
        st2, msg, _ = http("GET", f"/api/v1/messages/{j.get('id')}", token=token)
        check("remind_time HH:MM -> 用户时区下一个该时刻（pending）", st == 201 and st2 == 200 and msg.get("notified_at") is None and 0 < (_parse_utc(msg["notify_at"]) - datetime.now(timezone.utc)).total_seconds() <= 26 * 3600, f"{st} {msg.get('notify_at') if isinstance(msg, dict) else msg}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "remind_at": "not-a-date"}, token=src_tok)
        check("remind_at 非法格式 -> 422 validation_error", st == 422 and err_code(j) == "validation_error", f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "remind_at": "2099-01-01T00:00:00Z", "remind_after_seconds": 60}, token=src_tok)
        check("remind 字段互斥 -> 422 validation_error", st == 422 and err_code(j) == "validation_error", f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "remind_after_seconds": 0}, token=src_tok)
        check("remind_after_seconds=0 越界 -> 422", st == 422, f"{st}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "remind_time": "9:5"}, token=src_tok)
        check("remind_time 非 HH:MM -> 422", st == 422, f"{st}")

        # 9.7 dedup + remind：原地更新重算时间，id/seq 不变
        dk = f"dedup-remind-{suffix}"
        st, j1, _ = http("POST", "/api/v1/notify", {"title": "dedup-remind", "body": "v1", "dedup_key": dk, "remind_after_seconds": 600}, token=src_tok)
        st2, j2, _ = http("POST", "/api/v1/notify", {"title": "dedup-remind-2", "body": "v2", "dedup_key": dk, "remind_after_seconds": 3600}, token=src_tok)
        ok_dedup = st == 201 and st2 == 200 and j2.get("updated") is True and j2.get("id") == j1.get("id") and j2.get("seq") == j1.get("seq")
        shifted = False
        try:
            shifted = _parse_utc(j2["notify_at"]) > _parse_utc(j1["notify_at"]) + timedelta(minutes=10)
        except Exception:
            shifted = False
        st3, msg, _ = http("GET", f"/api/v1/messages/{j1.get('id')}", token=token)
        check("dedup+remind：id/seq 不变、notify_at 重算、仍为 pending", ok_dedup and shifted and st3 == 200 and msg.get("notified_at") is None, f"{st} {st2} {j2}")
        # dedup 不带 remind：保留原计划
        st4, j4, _ = http("POST", "/api/v1/notify", {"title": "dedup-remind-3", "body": "v3", "dedup_key": dk}, token=src_tok)
        st5, msg, _ = http("GET", f"/api/v1/messages/{j1.get('id')}", token=token)
        check("dedup 不带 remind：保留 pending 计划不被提前", st4 == 200 and msg.get("notified_at") is None and msg.get("notify_at") == j2.get("notify_at"), f"{st4} {msg.get('notify_at')}")

        # 9.8 ntfy 兼容：PUT + Delay + X-Remind-At
        st, j = raw_http("PUT", f"/api/v1/ntfy/{slug}", {"Authorization": f"Bearer {src_tok}", "Title": "ntfy-put", "Delay": "2s"}, b"put body")
        check("ntfy PUT + Delay:2s -> 200 event=message", st == 200 and isinstance(j, dict) and j.get("event") == "message", f"{st} {j}")
        st2, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('ntfy-put')}", token=token)
        check("ntfy Delay 消息到点前不可见", st2 == 200 and all(x.get("title") != "ntfy-put" for x in lst.get("items", [])), f"{st2}")
        time.sleep(3.4)
        st3, lst, _ = http("GET", f"/api/v1/messages?limit=5&q={_quote('ntfy-put')}", token=token)
        top = (lst.get("items") or [{}])[0] if isinstance(lst, dict) else {}
        check("ntfy Delay 到点后出现在列表", st3 == 200 and top.get("title") == "ntfy-put" and top.get("body") == "put body", f"{st3} {top.get('title')}")
        ntfy_future = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        st, j = raw_http("POST", f"/api/v1/ntfy/{slug}", {"Authorization": f"Bearer {src_tok}", "Title": "ntfy-remind", "X-Remind-At": ntfy_future}, b"remind body")
        st2, lst, _ = http("GET", f"/api/v1/messages?limit=100&q={_quote('ntfy-remind')}", token=token)
        st3, lst3, _ = http("GET", f"/api/v1/messages?limit=100&include_scheduled=1&q={_quote('ntfy-remind')}", token=token)
        sched = [x for x in lst3.get("items", []) if x.get("title") == "ntfy-remind"] if isinstance(lst3, dict) else []
        check("ntfy X-Remind-At 头 -> pending（默认列表不可见，include_scheduled 可见）",
              st == 200 and isinstance(j, dict) and j.get("event") == "message" and st2 == 200 and all(x.get("title") != "ntfy-remind" for x in lst.get("items", []))
              and len(sched) == 1 and sched[0].get("notified_at") is None and sched[0].get("notify_at") == ntfy_future,
              f"{st} {j} sched={sched[:1]}")
    except Exception as e:  # noqa: BLE001
        check("v1.1 段落异常", False, repr(e))

    # ---------- 10. v1.2：长期 API Key 推送 ----------
    section("10. v1.2 新特性（长期 API Key：创建 / 列表 / 轮换 / 吊销 / 推送）")
    try:
        st, j, _ = http("GET", "/api/v1/api-keys")
        check("GET /api-keys 无 Token -> 401", st == 401 and err_code(j) == "unauthorized", f"{st} {j}")
        st, j, _ = http("GET", "/api/v1/api-keys", token=token)
        base_count = len(j.get("items", [])) if isinstance(j, dict) else -1
        check("GET /api-keys 列表 -> 200 items 数组", st == 200 and isinstance(j, dict) and isinstance(j.get("items"), list), f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/api-keys", {"name": "   "}, token=token)
        check("创建 API Key 空名称 -> 422 validation_error", st == 422 and err_code(j) == "validation_error", f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/api-keys", {"name": "x" * 41}, token=token)
        check("创建 API Key 名称超 40 -> 422", st == 422, f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/api-keys", {"name": f"验收 Key {suffix}"}, token=token)
        ak = j.get("api_key") if isinstance(j, dict) else None
        key1 = j.get("key") if isinstance(j, dict) else None
        ak_id = ak.get("id") if isinstance(ak, dict) else None
        check("创建 API Key -> 201 + unk_ 明文一次 + 前缀=key[:10] + last_used_at=null 且不回传明文/哈希",
              st == 201 and isinstance(key1, str) and key1.startswith("unk_") and len(key1) > 30
              and isinstance(ak, dict) and ak.get("name") == f"验收 Key {suffix}" and ak.get("key_prefix") == key1[:10]
              and ak.get("created_at") and ak.get("last_used_at") is None and "key" not in ak and "key_hash" not in ak,
              f"{st} keys={list(j.keys()) if isinstance(j, dict) else j}")
        st, j, _ = http("GET", "/api/v1/api-keys", token=token)
        items = j.get("items", []) if isinstance(j, dict) else []
        mine = next((x for x in items if x.get("id") == ak_id), None)
        check("API Key 列表包含新 Key 且无明文/哈希字段",
              st == 200 and len(items) == base_count + 1 and bool(mine) and mine.get("key_prefix") == key1[:10]
              and all(("key" not in x and "key_hash" not in x) for x in items),
              f"{st} {items[-1:] if items else []}")
        st, j, _ = http("GET", "/api/v1/api-keys", token=key1)
        check("API Key 不能访问 session 接口（/api-keys -> 401）", st == 401, f"{st} {j}")
        st, j, _ = http("GET", "/api/v1/sources", token=key1)
        check("API Key 不能访问 session 接口（/sources -> 401）", st == 401, f"{st} {j}")
        st, j, _ = http("GET", "/api/v1/notify/ping", token=key1)
        ping_src = j.get("source") if isinstance(j, dict) else None
        check("API Key ping -> 200 ok + 默认来源 api（API 推送 / 🔑 / #FF6900 / priority=3）",
              st == 200 and j.get("ok") is True and isinstance(ping_src, dict) and ping_src.get("slug") == "api"
              and ping_src.get("name") == "API 推送" and ping_src.get("icon") == "🔑" and ping_src.get("color") == "#FF6900"
              and ping_src.get("default_priority") == 3,
              f"{st} {j}")

        # API Key 推送：默认来源 api
        t_api = f"api-default-{suffix}"
        st, j, _ = http("POST", "/api/v1/notify", {"title": t_api, "body": "hello from api key"}, token=key1)
        api_msg_id = j.get("id") if isinstance(j, dict) else None
        check("API Key 推送（Authorization: Bearer unk_）默认来源 -> 201", st == 201 and isinstance(api_msg_id, str), f"{st} {j}")
        st, msg, _ = http("GET", f"/api/v1/messages/{api_msg_id}", token=token)
        msrc = msg.get("source") if isinstance(msg, dict) else None
        check("API Key 默认来源消息：source.slug=api / 优先级=3",
              st == 200 and isinstance(msrc, dict) and msrc.get("slug") == "api" and msg.get("priority") == 3,
              json.dumps(msg, ensure_ascii=False)[:260] if isinstance(msg, dict) else str(msg))
        st, j, _ = http("GET", "/api/v1/api-keys", token=token)
        mine = next((x for x in (j.get("items", []) if isinstance(j, dict) else []) if x.get("id") == ak_id), None)
        check("成功推送后 last_used_at 被更新", st == 200 and bool(mine) and bool(mine.get("last_used_at")), f"{st} {mine}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"api-xkey-{suffix}", "body": "via X-API-Key", "priority": "high"},
                        headers={"X-API-Key": key1})
        xkey_id = j.get("id") if isinstance(j, dict) else None
        st2, msg, _ = http("GET", f"/api/v1/messages/{xkey_id}", token=token)
        check("API Key 推送（X-API-Key 头）+ priority=high -> 201 且 priority=4",
              st == 201 and st2 == 200 and msg.get("priority") == 4 and (msg.get("source") or {}).get("slug") == "api",
              f"{st} {st2} {msg.get('priority') if isinstance(msg, dict) else msg}")
        st, j, _ = http("GET", "/api/v1/notify/ping", headers={"X-API-Key": key1})
        check("X-API-Key 头 ping -> 200 ok", st == 200 and j.get("ok") is True, f"{st} {j}")
        st, j, _ = http("GET", "/api/v1/sources", token=token)
        api_srcs = [s for s in (j.get("items", []) if isinstance(j, dict) else []) if s.get("slug") == "api"]
        check("默认来源 api 幂等唯一（多次推送只建一个）", st == 200 and len(api_srcs) == 1, f"{st} n={len(api_srcs)}")

        # API Key 推送：指定来源
        t_src = f"api-src-{suffix}"
        st, j, _ = http("POST", "/api/v1/notify", {"title": t_src, "body": "with explicit source", "source": slug}, token=key1)
        src_msg_id = j.get("id") if isinstance(j, dict) else None
        st2, msg, _ = http("GET", f"/api/v1/messages/{src_msg_id}", token=token)
        msrc = msg.get("source") if isinstance(msg, dict) else None
        check("API Key 推送 + source=<slug> 归属该来源", st == 201 and st2 == 200 and isinstance(msrc, dict) and msrc.get("slug") == slug, f"{st} {msrc}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "source": f"no-such-source-{suffix}"}, token=key1)
        det = (j.get("error") or {}).get("details") if isinstance(j, dict) else None
        check("API Key 推送未知 source -> 422 且 details.field=source",
              st == 422 and err_code(j) == "validation_error" and isinstance(det, dict) and det.get("field") == "source", f"{st} {j}")
        st, j, _ = http("PATCH", f"/api/v1/sources/{src_id}", {"enabled": False}, token=token)
        st2, j2, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y", "source": slug}, token=key1)
        check("API Key 推送已停用 source -> 403", st == 200 and st2 == 403 and err_code(j2) == "forbidden", f"{st} {st2} {j2}")
        http("PATCH", f"/api/v1/sources/{src_id}", {"enabled": True}, token=token)
        st, j, _ = http("POST", "/api/v1/notify", {"title": f"api-ignore-{suffix}", "body": "z", "source": f"no-such-source-{suffix}"}, token=src_tok)
        ign_id = j.get("id") if isinstance(j, dict) else None
        st2, msg, _ = http("GET", f"/api/v1/messages/{ign_id}", token=token)
        check("来源 Token 推送忽略 body.source（仍归属 token 所属来源）",
              st == 201 and st2 == 200 and (msg.get("source") or {}).get("slug") == slug,
              f"{st} {st2} {(msg or {}).get('source') if isinstance(msg, dict) else msg}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y"}, token="unk_thisisnotarealkey000000000000000000000000000")
        check("伪造 API Key 推送 -> 401 unauthorized", st == 401 and err_code(j) == "unauthorized", f"{st} {j}")
        st, j = raw_http("POST", f"/api/v1/ntfy/{slug}", {"Authorization": f"Bearer {key1}", "Title": "ntfy-apikey"}, b"x")
        check("ntfy 端点不接受 API Key -> 401", st == 401, f"{st} {j}")

        # 轮换
        st, j, _ = http("POST", f"/api/v1/api-keys/{ak_id}/rotate", token=token)
        ak2 = j.get("api_key") if isinstance(j, dict) else None
        key2 = j.get("key") if isinstance(j, dict) else None
        check("轮换 API Key -> 200 + 新 unk_ Key（前缀更新、last_used_at 重置）",
              st == 200 and isinstance(key2, str) and key2.startswith("unk_") and key2 != key1
              and isinstance(ak2, dict) and ak2.get("id") == ak_id and ak2.get("key_prefix") == key2[:10] and ak2.get("last_used_at") is None,
              f"{st} {key2[:10] if isinstance(key2, str) else j}")
        st, j, _ = http("GET", "/api/v1/notify/ping", token=key1)
        check("轮换后旧 Key -> 401", st == 401, f"{st} {j}")
        st, j, _ = http("GET", "/api/v1/notify/ping", token=key2)
        check("轮换后新 Key -> 200", st == 200 and j.get("ok") is True, f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/api-keys/999999/rotate", token=token)
        check("轮换不存在的 Key -> 404 not_found", st == 404 and err_code(j) == "not_found", f"{st} {j}")

        # 吊销（软删除）
        st, _, _ = http("DELETE", f"/api/v1/api-keys/{ak_id}", token=token)
        st2, j2, _ = http("DELETE", f"/api/v1/api-keys/{ak_id}", token=token)
        check("删除 API Key -> 204；再次删除 -> 404", st == 204 and st2 == 404 and err_code(j2) == "not_found", f"{st} {st2} {j2}")
        st, j, _ = http("GET", "/api/v1/api-keys", token=token)
        check("已删除 Key 不再出现在列表", st == 200 and all(x.get("id") != ak_id for x in j.get("items", [])), f"{st}")
        st, j, _ = http("GET", "/api/v1/notify/ping", token=key2)
        check("已吊销 Key 推送 -> 401", st == 401 and err_code(j) == "unauthorized", f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y"}, token=key2)
        check("已吊销 Key 调用 /notify -> 401", st == 401 and err_code(j) == "unauthorized", f"{st} {j}")
    except Exception as e:  # noqa: BLE001
        check("v1.2 段落异常", False, repr(e))

    # ---------- 11. v1.3 新特性（来源 SVG 图标 / 推送级来源覆盖） ----------
    section("11. v1.3 新特性（来源 SVG 图标 / 推送级来源覆盖）")
    try:
        svg_slug = f"svg-{suffix}"
        valid_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            '<rect x="2" y="2" width="20" height="20" rx="5" fill="#2563EB"/>'
            '<path d="M7 12h10" stroke="#FFFFFF" stroke-width="2"/></svg>'
        )
        bad_svg = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'

        st, j, _ = http("POST", "/api/v1/notify", {"title": "x", "body": "y"}, token=token)
        check("session Token 不能直接调 /notify -> 401", st == 401, f"{st} {j}")

        st, j, _ = http("POST", "/api/v1/sources", {
            "name": "SVG 来源", "slug": svg_slug, "icon": "🧩", "icon_svg": valid_svg, "color": "#0EA5E9",
        }, token=token)
        s_src = j.get("source") if isinstance(j, dict) else None
        s_tok = j.get("token") if isinstance(j, dict) else None
        check("创建来源带合法 icon_svg -> 201 且回传序列化 SVG",
              st == 201 and isinstance(s_src, dict) and isinstance(s_src.get("icon_svg"), str)
              and "<svg" in s_src["icon_svg"] and isinstance(s_tok, str) and s_tok.startswith("uns_"),
              f"{st} {j if not isinstance(j, dict) else list(j.keys())}")
        svg_src_id = s_src.get("id") if isinstance(s_src, dict) else None

        st, j, _ = http("POST", "/api/v1/sources", {
            "name": "坏 SVG", "slug": f"badsvg-{suffix}", "icon_svg": bad_svg,
        }, token=token)
        det = (j.get("error") or {}).get("details") if isinstance(j, dict) else None
        check("创建来源非法 SVG（<script>）-> 422 validation_error 且 details.field=icon_svg",
              st == 422 and err_code(j) == "validation_error" and isinstance(det, dict) and det.get("field") == "icon_svg",
              f"{st} {j}")

        st, j, _ = http("PATCH", f"/api/v1/sources/{svg_src_id}", {"icon_svg": bad_svg}, token=token)
        det = (j.get("error") or {}).get("details") if isinstance(j, dict) else None
        check("PATCH 非法 SVG -> 422 且 details.field=icon_svg",
              st == 422 and isinstance(det, dict) and det.get("field") == "icon_svg", f"{st} {j}")

        st, j, _ = http("PATCH", f"/api/v1/sources/{svg_src_id}", {"icon_svg": ""}, token=token)
        check("PATCH icon_svg 空串 -> 清空为 null", st == 200 and j.get("icon_svg") is None, f"{st} {j}")
        st, j, _ = http("PATCH", f"/api/v1/sources/{svg_src_id}", {"icon_svg": valid_svg}, token=token)
        check("PATCH icon_svg 重新设置 -> 200 + 含 <svg",
              st == 200 and isinstance(j.get("icon_svg"), str) and "<svg" in j["icon_svg"], f"{st} {j}")

        # 推送级覆盖：不改来源档案
        st, j, _ = http("POST", "/api/v1/notify", {
            "title": f"部署完成-{suffix}", "body": "override demo",
            "source_name": "部署机器人", "source_icon_svg": valid_svg, "source_color": "#2563EB",
        }, token=s_tok)
        ov_id = j.get("id") if isinstance(j, dict) else None
        check("推送带 source_name/source_icon_svg/source_color -> 201", st == 201 and isinstance(ov_id, str), f"{st} {j}")
        st, msg, _ = http("GET", f"/api/v1/messages/{ov_id}", token=token)
        msrc = msg.get("source") if isinstance(msg, dict) else None
        check("消息 source 呈现覆盖值（name/icon_svg/color），slug 与 emoji icon 不变",
              st == 200 and isinstance(msrc, dict) and msrc.get("slug") == svg_slug and msrc.get("name") == "部署机器人"
              and msrc.get("icon") == "🧩" and msrc.get("color") == "#2563EB"
              and isinstance(msrc.get("icon_svg"), str) and "#2563EB" in msrc["icon_svg"],
              json.dumps(msrc, ensure_ascii=False)[:300] if isinstance(msrc, dict) else str(msrc))
        st, j, _ = http("GET", f"/api/v1/sources/{svg_src_id}", token=token)
        check("推送覆盖不改来源档案（name 仍 SVG 来源 / icon_svg 未被覆盖 / color 仍 #0EA5E9）",
              st == 200 and j.get("name") == "SVG 来源" and j.get("color") == "#0EA5E9"
              and isinstance(j.get("icon_svg"), str) and "#2563EB" in j["icon_svg"],
              f"{st} {j}")

        # 部分覆盖：只给 source_name，其余回退来源值
        st, j, _ = http("POST", "/api/v1/notify", {
            "title": f"部分覆盖-{suffix}", "body": "partial", "source_name": "临时名称",
        }, token=s_tok)
        part_id = j.get("id") if isinstance(j, dict) else None
        st2, msg, _ = http("GET", f"/api/v1/messages/{part_id}", token=token)
        msrc = msg.get("source") if isinstance(msg, dict) else None
        check("仅覆盖 source_name：name=临时名称，color/icon_svg 回退来源值",
              st == 201 and st2 == 200 and isinstance(msrc, dict) and msrc.get("name") == "临时名称"
              and msrc.get("color") == "#0EA5E9" and isinstance(msrc.get("icon_svg"), str),
              f"{st} {st2} {msrc}")

        # 推送级非法 SVG / 非法颜色
        st, j, _ = http("POST", "/api/v1/notify", {
            "title": "x", "body": "y", "source_icon_svg": bad_svg,
        }, token=s_tok)
        det = (j.get("error") or {}).get("details") if isinstance(j, dict) else None
        check("推送 source_icon_svg 含 <script> -> 422 且 details.field=source_icon_svg",
              st == 422 and isinstance(det, dict) and det.get("field") == "source_icon_svg", f"{st} {j}")
        st, j, _ = http("POST", "/api/v1/notify", {
            "title": "x", "body": "y", "source_color": "red",
        }, token=s_tok)
        check("推送 source_color 非法格式 -> 422", st == 422, f"{st} {j}")

        # 列表内嵌 source 同样带覆盖值
        st, j, _ = http("GET", "/api/v1/messages?limit=30", token=token)
        items = j.get("items", []) if isinstance(j, dict) else []
        listed = next((m for m in items if m.get("id") == ov_id), None)
        lsrc = listed.get("source") if isinstance(listed, dict) else None
        check("消息列表内嵌 source 与详情一致（name=部署机器人 / color=#2563EB）",
              st == 200 and isinstance(lsrc, dict) and lsrc.get("name") == "部署机器人" and lsrc.get("color") == "#2563EB",
              f"{st} {lsrc}")

        http("DELETE", f"/api/v1/sources/{svg_src_id}", token=token)
    except Exception as e:  # noqa: BLE001
        check("v1.3 段落异常", False, repr(e))

    # ---------- 汇总 ----------
    passed = sum(1 for ok, _, _ in RESULTS if ok)
    failed = [r for r in RESULTS if not r[0]]
    print("\n" + "=" * 60)
    print(f"验收结果：{passed}/{len(RESULTS)} 通过，{len(failed)} 失败")
    for _, name, detail in failed:
        print(f"  FAIL: {name}  -- {detail}")
    print("=" * 60)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())