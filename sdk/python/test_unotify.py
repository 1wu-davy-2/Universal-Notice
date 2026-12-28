#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unotify.py 的单元测试（纯标准库 unittest，本地起 http.server 桩）。

运行：
    python -m unittest discover -s sdk/python -p "test_*.py" -v
"""

import contextlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import unotify  # noqa: E402

GOOD_TOKEN = "uns_test_good_token_1234567890"
GOOD_API_KEY = "unk_test_good_apikey_1234567890"
GOOD_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    '<path d="M4 20V4l16 16V4" fill="none" stroke="#FFFFFF" stroke-width="3" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


class StubHandler(BaseHTTPRequestHandler):
    """模拟万能通知服务端：/api/v1/notify 与 /api/v1/notify/ping。"""

    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # 测试期间静默
        return

    # ---- 工具方法 -----------------------------------------------------
    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length > 0 else b""

    def _record(self, raw):
        item = {
            "method": self.command,
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "raw": raw,
        }
        if raw:
            try:
                item["json"] = json.loads(raw.decode("utf-8"))
            except Exception:
                item["json"] = None
        else:
            item["json"] = None
        self.server.requests.append(item)
        return item

    def _send_json(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status, code, message, details=None):
        err = {"code": code, "message": message}
        if details is not None:
            err["details"] = details
        self._send_json(status, {"error": err})

    def _authorized(self):
        auth = self.headers.get("Authorization")
        return auth == "Bearer %s" % GOOD_TOKEN or auth == "Bearer %s" % GOOD_API_KEY

    # ---- 路由 ---------------------------------------------------------
    def do_GET(self):
        self._record(b"")
        if self.path == "/api/v1/notify/ping":
            if not self._authorized():
                return self._error(401, "unauthorized", "invalid token")
            return self._send_json(200, {
                "ok": True,
                "source": {"id": 1, "slug": "mail", "name": "邮箱验证码", "icon": "📧",
                           "color": "#3B82F6", "default_priority": 4, "enabled": True,
                           "token_prefix": "uns_test", "created_at": "2026-12-27T13:00:00Z"},
            })
        if self.path == "/healthz":
            return self._send_json(200, {"status": "ok", "version": "1.0.0", "time": "2026-12-27T14:00:00Z"})
        return self._error(404, "not_found", "no such path")

    def do_POST(self):
        raw = self._read_body()
        item = self._record(raw)
        if self.path != "/api/v1/notify":
            return self._error(404, "not_found", "no such path")
        if not self._authorized():
            return self._error(401, "unauthorized", "invalid or missing token")
        payload = item["json"]
        if not isinstance(payload, dict):
            return self._error(400, "bad_request", "body must be a JSON object")
        title = payload.get("title") or ""
        if title == "trigger-422":
            return self._error(422, "validation_error", "title 与 body 至少一个非空",
                               details={"field": "title"})
        if title == "trigger-413":
            return self._error(413, "payload_too_large", "body too large")
        if title == "trigger-429":
            return self._error(429, "rate_limited", "too many requests")
        if payload.get("dedup_key") == "dup-hit":
            return self._send_json(200, {"id": "01JCX0000000000000000000DUP", "seq": 7,
                                         "created_at": "2026-12-27T14:00:00Z",
                                         "updated_at": "2026-12-27T14:01:00Z", "updated": True})
        return self._send_json(201, {"id": "01JCX0000000000000000000001", "seq": 5,
                                     "created_at": "2026-12-27T14:00:00Z",
                                     "updated_at": "2026-12-27T14:00:00Z", "updated": False,
                                     "notify_at": "2026-12-27T14:00:00Z"})


class StubServerTestCase(unittest.TestCase):
    """起一个随机端口的本地桩服务器，每个用例前清空请求记录。"""

    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
        cls.httpd.requests = []
        cls.port = cls.httpd.server_address[1]
        cls.url = "http://127.0.0.1:%d" % cls.port
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, kwargs={"poll_interval": 0.05})
        cls.thread.daemon = True
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        del self.httpd.requests[:]
        self.client = unotify.UnotifyClient(self.url, GOOD_TOKEN, timeout=5)

    # ---- 小工具 -------------------------------------------------------
    def last_request(self):
        self.assertTrue(self.httpd.requests, "桩服务器没有收到任何请求")
        return self.httpd.requests[-1]

    def run_cli(self, argv, env=None, stdin_text=None):
        """在当前进程内执行 main()，返回 (退出码, stdout, stderr)。"""
        out, err = io.StringIO(), io.StringIO()
        old_env = {}
        if env is not None:
            for key in ("UNOTIFY_URL", "UNOTIFY_TOKEN", "UNOTIFY_API_KEY", "UNOTIFY_SOURCE"):
                old_env[key] = os.environ.get(key)
                if key in env:
                    os.environ[key] = env[key]
                else:
                    os.environ.pop(key, None)
        old_stdin = sys.stdin
        if stdin_text is not None:
            sys.stdin = io.StringIO(stdin_text)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = unotify.main(argv)
                except SystemExit as exc:  # argparse 参数错误 / --help
                    code = exc.code if isinstance(exc.code, int) else 2
        finally:
            sys.stdin = old_stdin
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        return code, out.getvalue(), err.getvalue()


class ClientSendTests(StubServerTestCase):
    """UnotifyClient.send：请求方法/路径/头/JSON 体、响应解析。"""

    def test_send_request_shape(self):
        resp = self.client.send(
            title="GitHub 验证码",
            body="您的验证码是 **482913**，10 分钟内有效。",
            format="markdown",
            priority="high",
            tags=["验证码", "github"],
            code="482913",
            actions=[{"type": "copy", "label": "复制验证码", "value": "482913"}],
            click_url="https://github.com/login",
            dedup_key="github-login-code",
            ttl_seconds=600,
        )
        # 响应解析
        self.assertEqual(resp["seq"], 5)
        self.assertIs(resp["updated"], False)
        self.assertEqual(resp["id"], "01JCX0000000000000000000001")

        # 请求本身
        req = self.last_request()
        self.assertEqual(req["method"], "POST")
        self.assertEqual(req["path"], "/api/v1/notify")
        self.assertEqual(req["headers"]["authorization"], "Bearer %s" % GOOD_TOKEN)
        self.assertEqual(req["headers"]["content-type"], "application/json; charset=utf-8")
        self.assertIn("unotify-sdk", req["headers"]["user-agent"])
        self.assertEqual(req["json"], {
            "title": "GitHub 验证码",
            "body": "您的验证码是 **482913**，10 分钟内有效。",
            "format": "markdown",
            "priority": "high",
            "tags": ["验证码", "github"],
            "code": "482913",
            "actions": [{"type": "copy", "label": "复制验证码", "value": "482913"}],
            "click_url": "https://github.com/login",
            "dedup_key": "github-login-code",
            "ttl_seconds": 600,
        })
        # 中文必须原样 UTF-8 传输（ensure_ascii=False），不得被转义成 \uXXXX
        self.assertIn("验证码".encode("utf-8"), req["raw"])

    def test_send_omits_none_and_supports_aliases(self):
        self.client.send(title="仅标题", body=None, format=None, click="https://example.com/a",
                         ttl=120, priority=4, tags=None)
        payload = self.last_request()["json"]
        self.assertEqual(payload, {"title": "仅标题", "click_url": "https://example.com/a",
                                   "ttl_seconds": 120, "priority": 4})
        self.assertNotIn("body", payload)
        self.assertNotIn("format", payload)
        self.assertNotIn("tags", payload)

    def test_send_requires_title_or_body(self):
        with self.assertRaises(ValueError):
            self.client.send(format="markdown")
        with self.assertRaises(ValueError):
            self.client.send(title="", body=None)
        self.assertEqual(self.httpd.requests, [])

    def test_send_dedup_returns_updated(self):
        resp = self.client.send(title="磁盘告警", body="使用率 92%", dedup_key="dup-hit")
        self.assertIs(resp["updated"], True)
        self.assertEqual(resp["seq"], 7)
        self.assertNotEqual(resp["created_at"], resp["updated_at"])

    def test_base_url_normalization(self):
        c1 = unotify.UnotifyClient(self.url + "/", GOOD_TOKEN)
        self.assertEqual(c1.base_url, self.url)
        c2 = unotify.UnotifyClient("127.0.0.1:%d" % self.port, GOOD_TOKEN)
        self.assertEqual(c2.base_url, "http://127.0.0.1:%d" % self.port)
        self.assertEqual(c2.ping()["ok"], True)
        with self.assertRaises(ValueError):
            unotify.UnotifyClient("", GOOD_TOKEN)
        with self.assertRaises(ValueError):
            unotify.UnotifyClient("   ", GOOD_TOKEN)

    def test_from_env(self):
        old = {k: os.environ.get(k) for k in ("UNOTIFY_URL", "UNOTIFY_TOKEN")}
        try:
            os.environ["UNOTIFY_URL"] = self.url
            os.environ["UNOTIFY_TOKEN"] = GOOD_TOKEN
            client = unotify.UnotifyClient.from_env()
            self.assertEqual(client.base_url, self.url)
            self.assertEqual(client.token, GOOD_TOKEN)
            self.assertEqual(client.ping()["source"]["slug"], "mail")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class ClientConvenienceTests(StubServerTestCase):
    """send_code / send_report_file / ping。"""

    def test_send_code_default_payload(self):
        resp = self.client.send_code("482913")
        self.assertEqual(resp["seq"], 5)
        payload = self.last_request()["json"]
        self.assertEqual(payload["title"], "验证码")
        self.assertEqual(payload["format"], "markdown")
        self.assertEqual(payload["priority"], "high")
        self.assertEqual(payload["code"], "482913")
        self.assertEqual(payload["tags"], ["验证码"])
        self.assertEqual(payload["ttl_seconds"], 600)
        self.assertEqual(payload["actions"], [{"type": "copy", "label": "复制验证码", "value": "482913"}])
        self.assertIn("**482913**", payload["body"])
        self.assertIn("10 分钟", payload["body"])
        self.assertNotIn("来源：", payload["body"])

    def test_send_code_with_title_and_source_hint(self):
        self.client.send_code(123456, title="GitHub 登录验证码", source_hint="GitHub", ttl_seconds=300)
        payload = self.last_request()["json"]
        self.assertEqual(payload["title"], "GitHub 登录验证码")
        self.assertIn("来源：GitHub", payload["body"])
        self.assertIn("**123456**", payload["body"])
        self.assertIn("5 分钟", payload["body"])
        self.assertEqual(payload["code"], "123456")
        self.assertEqual(payload["ttl_seconds"], 300)
        self.assertNotIn("click_url", payload)

    def test_send_report_file(self):
        fd, path = tempfile.mkstemp(suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write("# AI 日报 · 12-27\n\n- 头条一\n- 头条二\n")
            resp = self.client.send_report_file(path, "AI 日报 · 12-27")
            self.assertEqual(resp["seq"], 5)
            payload = self.last_request()["json"]
            self.assertEqual(payload["title"], "AI 日报 · 12-27")
            self.assertEqual(payload["format"], "markdown")
            self.assertEqual(payload["priority"], "default")
            self.assertEqual(payload["body"], "# AI 日报 · 12-27\n\n- 头条一\n- 头条二\n")
        finally:
            os.unlink(path)

    def test_send_report_file_html_and_options(self):
        fd, path = tempfile.mkstemp(suffix=".html")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write("<h1>周报</h1><p>本周完成 <b>3</b> 项</p>")
            self.client.send_report_file(path, "周报 HTML", format="html", priority="low")
            payload = self.last_request()["json"]
            self.assertEqual(payload["format"], "html")
            self.assertEqual(payload["priority"], "low")
            self.assertTrue(payload["body"].startswith("<h1>周报</h1>"))
        finally:
            os.unlink(path)

    def test_send_report_file_missing_or_empty(self):
        with self.assertRaises(OSError):
            self.client.send_report_file(os.path.join(tempfile.gettempdir(), "definitely-missing-9f8a7b.md"), "x")
        fd, path = tempfile.mkstemp(suffix=".md")
        try:
            os.close(fd)
            with self.assertRaises(ValueError):
                self.client.send_report_file(path, "空文件")
        finally:
            os.unlink(path)
        self.assertEqual(self.httpd.requests, [])

    def test_ping(self):
        resp = self.client.ping()
        self.assertIs(resp["ok"], True)
        self.assertEqual(resp["source"]["slug"], "mail")
        self.assertEqual(resp["source"]["name"], "邮箱验证码")
        req = self.last_request()
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["path"], "/api/v1/notify/ping")
        self.assertEqual(req["headers"]["authorization"], "Bearer %s" % GOOD_TOKEN)
        self.assertIsNone(req["json"])


class ErrorParsingTests(StubServerTestCase):
    """HTTP 非 2xx 与连接错误：解析 {"error":{...}}、给出可读消息。"""

    def test_422_validation_error(self):
        with self.assertRaises(unotify.UnotifyError) as ctx:
            self.client.send(title="trigger-422", body="x")
        exc = ctx.exception
        self.assertEqual(exc.status, 422)
        self.assertEqual(exc.code, "validation_error")
        self.assertEqual(exc.message, "title 与 body 至少一个非空")
        self.assertEqual(exc.details, {"field": "title"})
        self.assertIn("422", str(exc))
        self.assertIn("validation_error", str(exc))

    def test_413_payload_too_large(self):
        with self.assertRaises(unotify.UnotifyError) as ctx:
            self.client.send(title="trigger-413", body="x")
        self.assertEqual(ctx.exception.status, 413)
        self.assertEqual(ctx.exception.code, "payload_too_large")

    def test_429_rate_limited(self):
        with self.assertRaises(unotify.UnotifyError) as ctx:
            self.client.send(title="trigger-429", body="x")
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(ctx.exception.code, "rate_limited")

    def test_401_bad_token(self):
        client = unotify.UnotifyClient(self.url, "uns_wrong_token", timeout=5)
        with self.assertRaises(unotify.UnotifyError) as ctx:
            client.send(title="t", body="b")
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(ctx.exception.code, "unauthorized")
        with self.assertRaises(unotify.UnotifyError) as ctx2:
            client.ping()
        self.assertEqual(ctx2.exception.status, 401)

    def test_non_json_error_body_falls_back_to_text(self):
        # 直接构造一个非 JSON 错误体，验证回退逻辑
        err = unotify._parse_error_body(502, b"<html>Bad Gateway</html>")
        self.assertEqual(err.status, 502)
        self.assertIsNone(err.code)
        self.assertIn("Bad Gateway", err.message)
        err2 = unotify._parse_error_body(500, b"")
        self.assertIn("HTTP 500", err2.message)

    def test_connection_refused_is_readable(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()  # 端口立刻释放，连接应被拒绝
        client = unotify.UnotifyClient("http://127.0.0.1:%d" % port, GOOD_TOKEN, timeout=2)
        with self.assertRaises(unotify.UnotifyError) as ctx:
            client.send(title="t", body="b")
        exc = ctx.exception
        self.assertIsNone(exc.status)
        self.assertIn("无法连接服务器", exc.message)
        self.assertIn("http://127.0.0.1:%d" % port, exc.message)


class CliTests(StubServerTestCase):
    """命令行：send / ping / test 的参数、输出、退出码与错误处理。"""

    def base_argv(self):
        return ["--url", self.url, "--token", GOOD_TOKEN]

    def test_cli_help(self):
        proc = subprocess.run([sys.executable, os.path.join(HERE, "unotify.py"), "--help"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        out = proc.stdout.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        for word in ("send", "ping", "test", "万能通知", "UNOTIFY_URL", "UNOTIFY_TOKEN", "--dedup-key", "--body-file"):
            self.assertIn(word, out)
        # 子命令帮助
        proc2 = subprocess.run([sys.executable, os.path.join(HERE, "unotify.py"), "send", "--help"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        out2 = proc2.stdout.decode("utf-8", "replace")
        self.assertEqual(proc2.returncode, 0)
        for word in ("--title", "--body-file", "--priority", "--copy", "--click", "--ttl", "--json"):
            self.assertIn(word, out2)

    def test_cli_send_full_options_json(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "验收 Markdown", "--format", "markdown", "--priority", "high",
            "--body", "# 标题\n- 项1\n- 项2", "--code", "778899",
            "--tag", "验证码,github", "--tag", "验收",
            "--copy", "482913", "--copy", "复制 API Key=sk-abc=def",
            "--click", "https://example.com/x", "--dedup-key", "cli-test", "--ttl", "600", "--json",
        ])
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        printed = json.loads(out)
        self.assertEqual(printed["seq"], 5)
        self.assertIs(printed["updated"], False)
        self.assertIn('"id": "01JCX0000000000000000000001"', out)

        payload = self.last_request()["json"]
        self.assertEqual(payload["title"], "验收 Markdown")
        self.assertEqual(payload["body"], "# 标题\n- 项1\n- 项2")
        self.assertEqual(payload["format"], "markdown")
        self.assertEqual(payload["priority"], "high")
        self.assertEqual(payload["code"], "778899")
        self.assertEqual(payload["tags"], ["验证码", "github", "验收"])
        self.assertEqual(payload["actions"], [
            {"type": "copy", "label": "复制验证码", "value": "482913"},
            {"type": "copy", "label": "复制 API Key", "value": "sk-abc=def"},
        ])
        self.assertEqual(payload["click_url"], "https://example.com/x")
        self.assertEqual(payload["dedup_key"], "cli-test")
        self.assertEqual(payload["ttl_seconds"], 600)

    def test_cli_send_priority_numeric_and_human_output(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "数字优先级", "--body", "x", "--priority", "5",
        ])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_request()["json"]["priority"], 5)
        self.assertIn("已推送", out)
        self.assertIn("seq=5", out)
        self.assertNotIn("{", out)  # 非 --json 时打印人话而不是 JSON

    def test_cli_send_dedup_updated_message(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "告警", "--body", "x", "--dedup-key", "dup-hit",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("原地更新", out)
        self.assertIn("seq=7", out)

    def test_cli_send_body_file_and_stdin(self):
        fd, path = tempfile.mkstemp(suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write("## 日报\n\n正文来自文件\n")
            code, out, err = self.run_cli(self.base_argv() + [
                "send", "--title", "AI 日报 · 12-27", "--body-file", path, "--format", "markdown",
            ])
            self.assertEqual(code, 0, err)
            payload = self.last_request()["json"]
            self.assertEqual(payload["body"], "## 日报\n\n正文来自文件\n")
            self.assertEqual(payload["format"], "markdown")
        finally:
            os.unlink(path)

        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "stdin 正文", "--body-file", "-",
        ], stdin_text="来自标准输入 **加粗**")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_request()["json"]["body"], "来自标准输入 **加粗**")

    def test_cli_body_and_body_file_mutually_exclusive(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "t", "--body", "a", "--body-file", "b.md"])
        self.assertEqual(code, 2)
        self.assertIn("not allowed with argument", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_send_title_only_and_missing_title_body(self):
        code, out, err = self.run_cli(self.base_argv() + ["send", "--title", "只有标题"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_request()["json"], {"title": "只有标题"})

        code, out, err = self.run_cli(self.base_argv() + ["send", "--format", "markdown"])
        self.assertEqual(code, 1)
        self.assertIn("--title", err)
        self.assertIn("--body", err)

    def test_cli_invalid_priority(self):
        code, out, err = self.run_cli(self.base_argv() + ["send", "--title", "t", "--priority", "7"])
        self.assertEqual(code, 2)
        self.assertIn("priority", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_too_many_copy_actions(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "t", "--body", "b", "--copy", "1", "--copy", "2", "--copy", "3", "--copy", "4",
        ])
        self.assertEqual(code, 1)
        self.assertIn("最多 3 个", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_server_error_exit_1_with_stderr(self):
        code, out, err = self.run_cli(self.base_argv() + ["send", "--title", "trigger-422", "--body", "b"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("HTTP 422", err)
        self.assertIn("validation_error", err)
        self.assertIn("至少一个非空", err)
        self.assertIn('详情：{"field": "title"}', err)

        code, out, err = self.run_cli(self.base_argv() + ["send", "--title", "trigger-429", "--body", "b"])
        self.assertEqual(code, 1)
        self.assertIn("rate_limited", err)
        self.assertIn("限流", err)

        code, out, err = self.run_cli(self.base_argv() + ["send", "--title", "trigger-413", "--body", "b"])
        self.assertEqual(code, 1)
        self.assertIn("payload_too_large", err)
        self.assertIn("65536", err)

    def test_cli_unauthorized_exit_1(self):
        code, out, err = self.run_cli(["--url", self.url, "--token", "uns_bad",
                                       "send", "--title", "t", "--body", "b"])
        self.assertEqual(code, 1)
        self.assertIn("401", err)
        self.assertIn("unauthorized", err)
        self.assertIn("Token", err)

    def test_cli_env_vars_and_override(self):
        env = {"UNOTIFY_URL": self.url, "UNOTIFY_TOKEN": GOOD_TOKEN}
        code, out, err = self.run_cli(["send", "--title", "env", "--body", "b", "--json"], env=env)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_request()["headers"]["authorization"], "Bearer %s" % GOOD_TOKEN)
        self.assertEqual(json.loads(out)["seq"], 5)

        # --url/--token 写在子命令后面也可，且优先于环境变量
        code, out, err = self.run_cli(
            ["send", "--url", self.url, "--token", GOOD_TOKEN, "--title", "override", "--body", "b"],
            env={"UNOTIFY_URL": "http://127.0.0.1:1", "UNOTIFY_TOKEN": "uns_nope"},
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_request()["json"]["title"], "override")

    def test_cli_missing_configuration(self):
        code, out, err = self.run_cli(["send", "--title", "t", "--body", "b"], env={})
        self.assertEqual(code, 1)
        self.assertIn("UNOTIFY_URL", err)

        code, out, err = self.run_cli(["send", "--title", "t", "--body", "b"],
                                      env={"UNOTIFY_URL": self.url})
        self.assertEqual(code, 1)
        self.assertIn("UNOTIFY_TOKEN", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_ping(self):
        code, out, err = self.run_cli(self.base_argv() + ["ping"], env={})
        self.assertEqual(code, 0, err)
        self.assertIn("Token 有效", out)
        self.assertIn("邮箱验证码", out)
        self.assertIn("slug=mail", out)

        code, out, err = self.run_cli(self.base_argv() + ["ping", "--json"], env={})
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {
            "ok": True,
            "source": {"id": 1, "slug": "mail", "name": "邮箱验证码", "icon": "📧",
                       "color": "#3B82F6", "default_priority": 4, "enabled": True,
                       "token_prefix": "uns_test", "created_at": "2026-12-27T13:00:00Z"},
        })

        code, out, err = self.run_cli(["--url", self.url, "--token", "uns_bad", "ping"], env={})
        self.assertEqual(code, 1)
        self.assertIn("401", err)

    def test_cli_test_command(self):
        code, out, err = self.run_cli(self.base_argv() + ["test"], env={})
        self.assertEqual(code, 0, err)
        self.assertIn("已推送", out)
        payload = self.last_request()["json"]
        self.assertEqual(payload["title"], "万能通知 · 测试")
        self.assertEqual(payload["code"], "123456")
        self.assertEqual(payload["format"], "markdown")
        self.assertIn("**", payload["body"])        # 加粗
        self.assertIn("\n- ", payload["body"])      # 列表
        self.assertIn("```", payload["body"])       # 代码块
        self.assertEqual(payload["actions"], [{"type": "copy", "label": "复制验证码", "value": "123456"}])

    def test_parse_copy_arg(self):
        self.assertEqual(unotify.parse_copy_arg("482913"),
                         {"type": "copy", "label": "复制验证码", "value": "482913"})
        self.assertEqual(unotify.parse_copy_arg("复制验证码=482913"),
                         {"type": "copy", "label": "复制验证码", "value": "482913"})
        self.assertEqual(unotify.parse_copy_arg("复制 Key=sk=1=2"),
                         {"type": "copy", "label": "复制 Key", "value": "sk=1=2"})
        self.assertEqual(unotify.parse_copy_arg("=a=b"),
                         {"type": "copy", "label": "复制验证码", "value": "a=b"})
        self.assertEqual(unotify.parse_copy_arg("=值带标签="),
                         {"type": "copy", "label": "复制验证码", "value": "值带标签="})
        with self.assertRaises(ValueError):
            unotify.parse_copy_arg("标签=")

    def test_split_tags(self):
        self.assertEqual(unotify._split_tags(None), [])
        self.assertEqual(unotify._split_tags(["a,b", " b , c", ""]), ["a", "b", "c"])
        self.assertEqual(unotify._split_tags(["x", "x,y"]), ["x", "y"])

    def test_priority_value(self):
        self.assertEqual(unotify._priority_value("high"), "high")
        self.assertEqual(unotify._priority_value(" URGENT "), "urgent")
        self.assertEqual(unotify._priority_value("1"), 1)
        self.assertEqual(unotify._priority_value("5"), 5)
        for bad in ("0", "6", "higer", "", "high1"):
            with self.assertRaises(Exception):
                unotify._priority_value(bad)


class ApiKeyTests(StubServerTestCase):
    """v1.2：长期 API Key（unk_）推送：鉴权头、source、互斥校验、环境变量读取。"""

    def test_mutex_token_and_api_key(self):
        with self.assertRaises(ValueError):
            unotify.UnotifyClient(self.url, token=GOOD_TOKEN, api_key=GOOD_API_KEY)

    def test_api_key_send_uses_bearer_and_source(self):
        client = unotify.UnotifyClient(self.url, api_key=GOOD_API_KEY, source="github", timeout=5)
        resp = client.send(title="部署完成", body="v1.2 已上线")
        self.assertEqual(resp["seq"], 5)
        req = self.last_request()
        self.assertEqual(req["headers"]["authorization"], "Bearer %s" % GOOD_API_KEY)
        self.assertEqual(req["json"]["source"], "github")
        self.assertEqual(req["json"]["title"], "部署完成")

    def test_api_key_send_without_source_omits_field(self):
        client = unotify.UnotifyClient(self.url, api_key=GOOD_API_KEY, timeout=5)
        client.send(title="t", body="b")
        self.assertNotIn("source", self.last_request()["json"])

    def test_api_key_ping(self):
        client = unotify.UnotifyClient(self.url, api_key=GOOD_API_KEY, source="github", timeout=5)
        resp = client.ping()
        self.assertIs(resp["ok"], True)
        req = self.last_request()
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["headers"]["authorization"], "Bearer %s" % GOOD_API_KEY)

    def test_from_env_api_key(self):
        old = {k: os.environ.get(k) for k in
               ("UNOTIFY_URL", "UNOTIFY_TOKEN", "UNOTIFY_API_KEY", "UNOTIFY_SOURCE")}
        try:
            os.environ["UNOTIFY_URL"] = self.url
            os.environ.pop("UNOTIFY_TOKEN", None)
            os.environ["UNOTIFY_API_KEY"] = GOOD_API_KEY
            os.environ["UNOTIFY_SOURCE"] = "github"
            client = unotify.UnotifyClient.from_env()
            self.assertEqual(client.token, "")
            self.assertEqual(client.api_key, GOOD_API_KEY)
            self.assertEqual(client.source, "github")
            self.assertEqual(client.ping()["source"]["slug"], "mail")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_cli_api_key_and_source(self):
        code, out, err = self.run_cli(
            ["--url", self.url, "--api-key", GOOD_API_KEY, "--source", "github",
             "send", "--title", "API Key 推送", "--body", "b", "--json"],
            env={},
        )
        self.assertEqual(code, 0, err)
        req = self.last_request()
        self.assertEqual(req["headers"]["authorization"], "Bearer %s" % GOOD_API_KEY)
        self.assertEqual(req["json"]["source"], "github")
        self.assertEqual(req["json"]["title"], "API Key 推送")

    def test_cli_api_key_env(self):
        env = {"UNOTIFY_URL": self.url, "UNOTIFY_API_KEY": GOOD_API_KEY, "UNOTIFY_SOURCE": "ci"}
        code, out, err = self.run_cli(["send", "--title", "env", "--body", "b"], env=env)
        self.assertEqual(code, 0, err)
        req = self.last_request()
        self.assertEqual(req["headers"]["authorization"], "Bearer %s" % GOOD_API_KEY)
        self.assertEqual(req["json"]["source"], "ci")

    def test_cli_token_and_api_key_mutex(self):
        code, out, err = self.run_cli(
            ["--url", self.url, "--token", GOOD_TOKEN, "--api-key", GOOD_API_KEY,
             "send", "--title", "t", "--body", "b"],
            env={},
        )
        self.assertEqual(code, 1)
        self.assertIn("不能同时提供", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_missing_credential(self):
        code, out, err = self.run_cli(["send", "--title", "t", "--body", "b"],
                                      env={"UNOTIFY_URL": self.url})
        self.assertEqual(code, 1)
        self.assertIn("UNOTIFY_TOKEN", err)
        self.assertIn("UNOTIFY_API_KEY", err)
        self.assertEqual(self.httpd.requests, [])


class V11Tests(StubServerTestCase):
    """v1.1：format=image/auto、定时提醒三参数、notify_at 输出。"""

    def base_argv(self):
        return ["--url", self.url, "--token", GOOD_TOKEN]

    def test_cli_format_image_and_auto(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "图片", "--format", "image", "--body", "https://example.com/a.png",
        ])
        self.assertEqual(code, 0, err)
        payload = self.last_request()["json"]
        self.assertEqual(payload["format"], "image")
        self.assertEqual(payload["body"], "https://example.com/a.png")

        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "自动", "--format", "auto", "--body", "**加粗**",
        ])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_request()["json"]["format"], "auto")

    def test_cli_remind_at_payload(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "定时", "--body", "x", "--remind-at", "2026-12-28T09:00:00Z", "--json",
        ])
        self.assertEqual(code, 0, err)
        payload = self.last_request()["json"]
        self.assertEqual(payload["remind_at"], "2026-12-28T09:00:00Z")
        self.assertNotIn("remind_after_seconds", payload)
        self.assertNotIn("remind_time", payload)

    def test_cli_remind_after_seconds_payload(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "延时", "--body", "x", "--remind-after-seconds", "600", "--json",
        ])
        self.assertEqual(code, 0, err)
        payload = self.last_request()["json"]
        self.assertEqual(payload["remind_after_seconds"], 600)
        self.assertNotIn("remind_at", payload)
        self.assertNotIn("remind_time", payload)

    def test_cli_remind_time_payload(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "每日提醒", "--body", "x", "--remind-time", "09:00", "--json",
        ])
        self.assertEqual(code, 0, err)
        payload = self.last_request()["json"]
        self.assertEqual(payload["remind_time"], "09:00")
        self.assertNotIn("remind_at", payload)
        self.assertNotIn("remind_after_seconds", payload)

    def test_cli_remind_mutex_rejected_locally(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "t", "--body", "b",
            "--remind-at", "2026-12-28T09:00:00Z", "--remind-time", "09:00",
        ])
        self.assertEqual(code, 2)
        self.assertIn("not allowed with argument", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_remind_after_seconds_out_of_range(self):
        for bad in ("0", "2592001"):
            code, out, err = self.run_cli(self.base_argv() + [
                "send", "--title", "t", "--body", "b", "--remind-after-seconds", bad,
            ])
            self.assertEqual(code, 1, err)
            self.assertIn("remind-after-seconds", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_remind_time_bad_format(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "t", "--body", "b", "--remind-time", "9:00",
        ])
        self.assertEqual(code, 1)
        self.assertIn("HH:MM", err)
        self.assertEqual(self.httpd.requests, [])

    def test_print_result_includes_notify_at(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            unotify._print_send_result(
                {"id": "01JCX", "seq": 5, "created_at": "2026-12-27T14:00:00Z",
                 "notify_at": "2026-12-27T15:00:00Z"},
                False,
            )
        self.assertIn("notify_at=2026-12-27T15:00:00Z", buf.getvalue())

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            unotify._print_send_result(
                {"id": "01JCX", "seq": 5, "notify_at": "2026-12-27T15:00:00Z"}, True,
            )
        self.assertIn('"notify_at": "2026-12-27T15:00:00Z"', buf.getvalue())

    def test_cli_output_includes_notify_at(self):
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "t", "--body", "b",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("notify_at=2026-12-27T14:00:00Z", out)

    def test_version(self):
        self.assertEqual(unotify.__version__, "1.4.0")


class V13SourceOverrideTests(StubServerTestCase):
    """v1.3：推送级来源展示覆盖（source_name / source_icon_svg / source_color）。"""

    def base_argv(self):
        return ["--url", self.url, "--token", GOOD_TOKEN]

    def test_client_defaults_included_in_payload(self):
        client = unotify.UnotifyClient(
            self.url,
            GOOD_TOKEN,
            source_name="部署机器人",
            source_icon_svg=GOOD_SVG,
            source_color="#2563EB",
            timeout=5,
        )
        client.send(title="部署完成", body="v1.3 已上线")
        payload = self.last_request()["json"]
        self.assertEqual(payload["source_name"], "部署机器人")
        self.assertEqual(payload["source_icon_svg"], GOOD_SVG)
        self.assertEqual(payload["source_color"], "#2563EB")

    def test_client_without_overrides_omits_fields(self):
        # 旧行为回归：未提供覆盖字段时 payload 不出现这些键
        self.client.send(title="仅标题", body="b")
        payload = self.last_request()["json"]
        self.assertNotIn("source_name", payload)
        self.assertNotIn("source_icon_svg", payload)
        self.assertNotIn("source_color", payload)

    def test_explicit_send_kwarg_overrides_client_default(self):
        client = unotify.UnotifyClient(
            self.url,
            GOOD_TOKEN,
            source_name="默认来源名",
            source_color="#2563EB",
            timeout=5,
        )
        client.send(title="t", body="b", source_name="覆盖来源名", source_color="#FF6900")
        payload = self.last_request()["json"]
        self.assertEqual(payload["source_name"], "覆盖来源名")
        self.assertEqual(payload["source_color"], "#FF6900")
        self.assertNotIn("source_icon_svg", payload)

    def test_none_overrides_are_omitted(self):
        client = unotify.UnotifyClient(
            self.url,
            GOOD_TOKEN,
            source_name=None,
            source_icon_svg=None,
            source_color=None,
            timeout=5,
        )
        client.send(title="t", body="b")
        payload = self.last_request()["json"]
        self.assertNotIn("source_name", payload)
        self.assertNotIn("source_icon_svg", payload)
        self.assertNotIn("source_color", payload)

    def test_cli_source_override_flags(self):
        fd, path = tempfile.mkstemp(suffix=".svg")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write(GOOD_SVG)
            code, out, err = self.run_cli(self.base_argv() + [
                "send", "--title", "部署完成", "--body", "b",
                "--source-name", "部署机器人", "--source-color", "#2563EB",
                "--source-icon-svg-file", path, "--json",
            ])
            self.assertEqual(code, 0, err)
            payload = self.last_request()["json"]
            self.assertEqual(payload["source_name"], "部署机器人")
            self.assertEqual(payload["source_color"], "#2563EB")
            self.assertEqual(payload["source_icon_svg"], GOOD_SVG)
        finally:
            os.unlink(path)

    def test_cli_missing_svg_file_exits_1(self):
        missing = os.path.join(tempfile.gettempdir(), "definitely-missing-9f8a7b.svg")
        code, out, err = self.run_cli(self.base_argv() + [
            "send", "--title", "t", "--body", "b", "--source-icon-svg-file", missing,
        ])
        self.assertEqual(code, 1)
        self.assertIn("读取文件失败", err)
        self.assertEqual(self.httpd.requests, [])

    def test_cli_source_override_env(self):
        old = {k: os.environ.get(k) for k in ("UNOTIFY_SOURCE_NAME", "UNOTIFY_SOURCE_COLOR")}
        try:
            os.environ["UNOTIFY_SOURCE_NAME"] = "环境来源名"
            os.environ["UNOTIFY_SOURCE_COLOR"] = "#2563EB"
            code, out, err = self.run_cli(
                ["send", "--title", "env", "--body", "b", "--json"],
                env={"UNOTIFY_URL": self.url, "UNOTIFY_TOKEN": GOOD_TOKEN},
            )
            self.assertEqual(code, 0, err)
            payload = self.last_request()["json"]
            self.assertEqual(payload["source_name"], "环境来源名")
            self.assertEqual(payload["source_color"], "#2563EB")
            self.assertNotIn("source_icon_svg", payload)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_cli_help_lists_new_flags(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "unotify.py"), "send", "--help"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
        )
        out = proc.stdout.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0)
        for flag in ("--source-name", "--source-icon-svg-file", "--source-color"):
            self.assertIn(flag, out)

    def test_from_env_reads_override_env(self):
        old = {k: os.environ.get(k) for k in
               ("UNOTIFY_URL", "UNOTIFY_TOKEN", "UNOTIFY_SOURCE_NAME",
                "UNOTIFY_SOURCE_ICON_SVG", "UNOTIFY_SOURCE_COLOR")}
        try:
            os.environ["UNOTIFY_URL"] = self.url
            os.environ["UNOTIFY_TOKEN"] = GOOD_TOKEN
            os.environ["UNOTIFY_SOURCE_NAME"] = "env 来源名"
            os.environ["UNOTIFY_SOURCE_ICON_SVG"] = GOOD_SVG
            os.environ["UNOTIFY_SOURCE_COLOR"] = "#2563EB"
            client = unotify.UnotifyClient.from_env()
            self.assertEqual(client.source_name, "env 来源名")
            self.assertEqual(client.source_icon_svg, GOOD_SVG)
            self.assertEqual(client.source_color, "#2563EB")
            client.send(title="env svg")
            payload = self.last_request()["json"]
            self.assertEqual(payload["source_name"], "env 来源名")
            self.assertEqual(payload["source_icon_svg"], GOOD_SVG)
            self.assertEqual(payload["source_color"], "#2563EB")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main(verbosity=2)
