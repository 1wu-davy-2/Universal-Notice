#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""万能通知 Universal Notice · Python SDK / 命令行工具（单文件、纯标准库）。

- 运行环境：Python >= 3.8，无需安装任何第三方依赖。
- 既可以被 ``import`` 当库用：:

      from unotify import UnotifyClient
      client = UnotifyClient("https://notice.example.com", "uns_xxx")
      client.send(title="备份完成", body="**成功**", format="markdown", priority="high")
      client.send_code("482913", source_hint="GitHub")
      client.send_report_file("report.md", title="AI 日报 · 12-27")
      client.ping()

- 也可以当命令行用：``python unotify.py send --title ... --body ...``
  （``--help`` 查看完整中文说明）

环境变量：
  UNOTIFY_URL          服务地址，如 https://notice.example.com 或 http://127.0.0.1:8080
  UNOTIFY_TOKEN        来源 Token（控制台「来源」页创建来源时只显示一次，uns_ 开头）
  UNOTIFY_API_KEY      长期推送 API Key（控制台「API Key」页创建，unk_ 开头）；与 UNOTIFY_TOKEN 互斥
  UNOTIFY_SOURCE       可选：推送归属来源 slug（仅 API Key 推送有效）
  UNOTIFY_SOURCE_NAME  可选：本条消息覆盖展示的服务名称
  UNOTIFY_SOURCE_ICON_SVG 可选：本条消息覆盖展示的 SVG 图标源码（≤4096 字符）
  UNOTIFY_SOURCE_COLOR 可选：本条消息覆盖展示的来源颜色（#RRGGBB）
  命令行 --url / --token / --api-key / --source 优先于环境变量。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

__version__ = "1.4.0"
__all__ = ["UnotifyClient", "UnotifyError", "PRIORITY_NAMES", "main"]

DEFAULT_TIMEOUT = 15  # 秒
NOTIFY_PATH = "/api/v1/notify"
PING_PATH = "/api/v1/notify/ping"
PRIORITY_NAMES = ("min", "low", "default", "high", "urgent")
REMIND_SECONDS_MIN = 1
REMIND_SECONDS_MAX = 2592000
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class UnotifyError(Exception):
    """SDK 统一异常。

    属性：
      message  人类可读的错误描述
      status   HTTP 状态码（连接失败时为 None）
      code     服务端错误码，如 ``validation_error`` / ``rate_limited`` / ``unauthorized``
      details  服务端返回的附加信息（dict 或 None）
    """

    def __init__(self, message, status=None, code=None, details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details

    def __str__(self):
        if self.status is not None or self.code:
            tag = []
            if self.status is not None:
                tag.append("HTTP %s" % self.status)
            if self.code:
                tag.append(str(self.code))
            return "[%s] %s" % (" ".join(tag), self.message)
        return self.message


def _normalize_base_url(base_url):
    """去掉首尾空白和末尾斜杠；没写协议时默认补 http://。"""
    if not base_url or not str(base_url).strip():
        raise ValueError("缺少服务地址：请传入 base_url，或设置环境变量 UNOTIFY_URL")
    url = str(base_url).strip().rstrip("/")
    if "://" not in url:
        url = "http://" + url
    return url


def _parse_error_body(status, raw):
    """解析服务端错误体 {"error":{"code","message","details"?}}，解析失败时退回 HTTP 状态。"""
    code = None
    message = None
    details = None
    text = raw.decode("utf-8", "replace").strip() if raw else ""
    if text:
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
        if isinstance(doc, dict) and isinstance(doc.get("error"), dict):
            err = doc["error"]
            code = err.get("code")
            message = err.get("message")
            details = err.get("details")
    if not message:
        message = text[:300] if text else ("服务器返回 HTTP %s" % status)
    return UnotifyError(message, status=status, code=code, details=details)


class UnotifyClient(object):
    """万能通知客户端（来源 Token 或长期 API Key 维度：只能推送与自检，不能读写收件箱）。"""

    def __init__(self, base_url, token=None, *, api_key=None, source=None,
                 source_name=None, source_icon_svg=None, source_color=None,
                 timeout=DEFAULT_TIMEOUT):
        self.base_url = _normalize_base_url(base_url)
        self.token = (token or "").strip()
        self.api_key = (api_key or "").strip()
        self.source = (source or "").strip() or None
        # 推送级来源展示覆盖（仅覆盖本条消息，不修改 sources 表）；None = 不写入 payload
        self.source_name = source_name
        self.source_icon_svg = source_icon_svg
        self.source_color = source_color
        self.timeout = timeout
        if self.token and self.api_key:
            raise ValueError("来源 Token 与 API Key 不能同时提供：请二选一")

    @classmethod
    def from_env(cls, timeout=DEFAULT_TIMEOUT):
        """从环境变量 UNOTIFY_URL / UNOTIFY_TOKEN / UNOTIFY_API_KEY / UNOTIFY_SOURCE /
        UNOTIFY_SOURCE_NAME / UNOTIFY_SOURCE_ICON_SVG / UNOTIFY_SOURCE_COLOR 构造客户端。"""
        return cls(
            os.environ.get("UNOTIFY_URL", ""),
            token=os.environ.get("UNOTIFY_TOKEN", ""),
            api_key=os.environ.get("UNOTIFY_API_KEY", ""),
            source=os.environ.get("UNOTIFY_SOURCE", ""),
            source_name=os.environ.get("UNOTIFY_SOURCE_NAME") or None,
            source_icon_svg=os.environ.get("UNOTIFY_SOURCE_ICON_SVG") or None,
            source_color=os.environ.get("UNOTIFY_SOURCE_COLOR") or None,
            timeout=timeout,
        )

    # ------------------------------------------------------------------ 底层请求
    def _request(self, method, path, payload=None):
        url = self.base_url + path
        headers = {
            "Accept": "application/json",
            "User-Agent": "unotify-sdk/%s" % __version__,
        }
        if self.api_key:
            headers["Authorization"] = "Bearer %s" % self.api_key
        elif self.token:
            headers["Authorization"] = "Bearer %s" % self.token
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                status = getattr(resp, "status", None) or resp.getcode()
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:  # pragma: no cover - 读取失败时给空
                raw = b""
            raise _parse_error_body(exc.code, raw) from None
        except urllib.error.URLError as exc:
            raise UnotifyError(
                "无法连接服务器 %s（%s）。请检查：1) 地址是否正确、是否带 https://；"
                "2) 服务器是否已启动、防火墙/安全组是否放行；3) 设备网络是否可达。" % (self.base_url, exc.reason)
            ) from None
        except (TimeoutError, OSError) as exc:
            raise UnotifyError(
                "请求 %s 失败（%s）。请检查网络连通性与超时设置（当前 %ss）。"
                % (self.base_url, exc, self.timeout)
            ) from None
        if not raw:
            return {}
        text = raw.decode("utf-8", "replace")
        try:
            return json.loads(text)
        except ValueError:
            return {"raw": text}

    # ------------------------------------------------------------------ 库 API
    def send(self, **fields):
        """推送一条通知，返回服务端 JSON：{"id","seq","created_at","updated_at","updated"}。

        可传字段（与契约 POST /api/v1/notify 一致，值为 None 的字段会被忽略）：
          title, body, format, priority, tags, code, actions, click_url, dedup_key,
          ttl_seconds, source_name, source_icon_svg, source_color
        便捷别名：click -> click_url，ttl -> ttl_seconds。
        构造客户端时传入的 source_name / source_icon_svg / source_color 作为默认值，
        被本方法显式传入的同名字段覆盖。
        """
        payload = {}
        for key, value in fields.items():
            if value is None:
                continue
            payload[key] = value
        if "click" in payload:
            payload.setdefault("click_url", payload.pop("click"))
        if "ttl" in payload:
            payload.setdefault("ttl_seconds", payload.pop("ttl"))
        if self.source:
            payload.setdefault("source", self.source)
        for attr, field in (
            ("source_name", "source_name"),
            ("source_icon_svg", "source_icon_svg"),
            ("source_color", "source_color"),
        ):
            value = getattr(self, attr)
            if value is not None:
                payload.setdefault(field, value)
        if not payload.get("title") and not payload.get("body"):
            raise ValueError("title 与 body 至少提供一个非空字段")
        return self._request("POST", NOTIFY_PATH, payload)

    def send_code(self, code, title="验证码", source_hint=None, ttl_seconds=600):
        """推送一条验证码通知：Markdown 正文 + 高优先级 + code + 「复制验证码」动作 + TTL。"""
        code = str(code)
        try:
            minutes = max(1, int(ttl_seconds) // 60)
        except (TypeError, ValueError):
            minutes = 10
        lines = []
        if source_hint:
            lines.append("来源：%s" % source_hint)
        lines.append("您的验证码是 **%s**，%d 分钟内有效。" % (code, minutes))
        return self.send(
            title=title,
            body="\n\n".join(lines),
            format="markdown",
            priority="high",
            tags=["验证码"],
            code=code,
            actions=[{"type": "copy", "label": "复制验证码", "value": code}],
            ttl_seconds=int(ttl_seconds) if ttl_seconds else None,
        )

    def send_report_file(self, path, title, format="markdown", priority="default"):
        """读取本地文本文件（UTF-8）作为正文推送，适用于日报/周报等长文。"""
        with open(path, "r", encoding="utf-8", errors="replace") as fp:
            body = fp.read()
        if not body.strip():
            raise ValueError("文件内容为空：%s" % path)
        return self.send(title=title, body=body, format=format, priority=priority)

    def ping(self):
        """调用 GET /api/v1/notify/ping 校验来源 Token，返回 {"ok": true, "source": {...}}。"""
        return self._request("GET", PING_PATH)


# ====================================================================== CLI 辅助
def _priority_value(text):
    """校验 --priority：名称（min/low/default/high/urgent）或 1..5 整数。"""
    raw = str(text).strip().lower()
    if raw in PRIORITY_NAMES:
        return raw
    if raw.isdigit() and 1 <= int(raw) <= 5:
        return int(raw)
    raise argparse.ArgumentTypeError(
        "priority 只能是 min/low/default/high/urgent 或 1-5，收到：%r" % text
    )


def _int_value(text):
    try:
        return int(str(text).strip())
    except ValueError:
        raise argparse.ArgumentTypeError("需要整数，收到：%r" % text)


def _split_tags(values):
    """--tag 可多次传入，也可用逗号分隔；去空白、去空项、保序去重。"""
    result = []
    for value in values or []:
        for part in str(value).split(","):
            item = part.strip()
            if item and item not in result:
                result.append(item)
    return result


def parse_copy_arg(text):
    """把 --copy 参数解析成 action 字典。

    支持两种写法：
      "标签=值"   例：--copy "复制验证码=482913"、--copy "复制 API Key=sk-abc=def"（按第一个 = 切分）
      "值"        例：--copy 482913  -> 标签固定为「复制验证码」
      "=值"       值本身以 = 开头时用这种写法强制当值处理
    """
    raw = str(text)
    if raw.startswith("="):
        label, value = "复制验证码", raw[1:]
    elif "=" in raw:
        label, value = raw.split("=", 1)
        label = label.strip() or "复制验证码"
    else:
        label, value = "复制验证码", raw
    value = value.strip()
    if not value:
        raise ValueError("--copy 的值不能为空：%r" % text)
    return {"type": "copy", "label": label.strip()[:20], "value": value[:1024]}


TEST_TITLE = "万能通知 · 测试"


def _test_payload():
    body = (
        "这是一条来自 **unotify.py test** 的测试通知。\n\n"
        "- 看到这条消息，说明「服务器 → 手机」推送链路已经打通 ✅\n"
        "- 点通知上的 **复制验证码** 按钮，可验证一键复制功能\n"
        "- 完整 Markdown、HTML、长文报告请在控制台或 App 详情页查看\n\n"
        "```\n"
        "code: 123456\n"
        "```\n\n"
        "> 如果没收到：请对照 docs/05-小米澎湃OS设置指南.md 检查自启动、省电策略与锁定后台。"
    )
    return dict(
        title=TEST_TITLE,
        body=body,
        format="markdown",
        priority="high",
        tags=["测试"],
        code="123456",
        actions=[{"type": "copy", "label": "复制验证码", "value": "123456"}],
        ttl_seconds=3600,
    )


HELP_EPILOG = """\
示例：
  # 1) 用环境变量提供地址与 Token（推荐），先自检 Token
  set UNOTIFY_URL=https://notice.example.com
  set UNOTIFY_TOKEN=uns_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
  python unotify.py ping

  # 2) 发一条 Markdown 通知（验证码 + 复制按钮）
  python unotify.py send --title "GitHub 验证码" \\
      --body "您的验证码是 **482913**，10 分钟内有效。" \\
      --format markdown --priority high --code 482913 --ttl 600

  # 3) 发一条 API Key（code 格式 + 自定义复制标签），并打印响应 JSON
  python unotify.py send --title "OpenAI 新 Key" --body-file key.txt \\
      --format code --priority high --copy "复制 API Key=sk-xxxx" --json

  # 4) 长文日报：直接读文件
  python unotify.py send --title "AI 日报 · 12-27" --body-file report.md --format markdown

  # 5) 监控告警：同 dedup_key 原地更新，ttl 到期自动消失
  python unotify.py send --title "磁盘告警" --body "使用率 92%" \\
      --priority urgent --dedup-key disk-usage --ttl 3600

  # 6) 发一条内置测试通知（标题「万能通知 · 测试」+ 验证码 123456）
  python unotify.py test

  # 7) 用长期 API Key 推送（与 --token 互斥；--source 可选，指定归属来源 slug）
  set UNOTIFY_API_KEY=unk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
  python unotify.py send --title "部署完成" --body "v1.2 已上线" --source github

退出码：0 成功；1 网络错误或服务端返回非 2xx；2 命令行参数错误。
"""


def build_parser():
    parser = argparse.ArgumentParser(
        prog="unotify.py",
        description="万能通知 Universal Notice 命令行工具（单文件纯标准库）。用来源 Token 推送通知、自检 Token。",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--url", help="服务地址，覆盖环境变量 UNOTIFY_URL（如 https://notice.example.com）")
    parser.add_argument("--token", help="来源 Token（uns_ 开头），覆盖环境变量 UNOTIFY_TOKEN；与 --api-key 互斥")
    parser.add_argument("--api-key", help="长期 API Key（unk_ 开头），覆盖环境变量 UNOTIFY_API_KEY；与 --token 互斥")
    parser.add_argument("--source", help="可选：推送归属来源 slug（仅 API Key 推送有效），覆盖环境变量 UNOTIFY_SOURCE")
    parser.add_argument("--source-name", help="可选：本条消息覆盖展示的服务名称，覆盖环境变量 UNOTIFY_SOURCE_NAME")
    parser.add_argument(
        "--source-icon-svg-file",
        metavar="PATH",
        help="可选：读取本地 .svg 文件文本作为本条消息的 source_icon_svg（≤4096 字符）",
    )
    parser.add_argument("--source-color", help="可选：本条消息覆盖展示的来源颜色（#RRGGBB），覆盖环境变量 UNOTIFY_SOURCE_COLOR")
    parser.add_argument("--version", action="version", version="unotify.py %s" % __version__)
    sub = parser.add_subparsers(dest="command", metavar="{send,ping,test}", title="子命令")
    sub.required = True

    def add_conn_args(sp):
        # 允许把 --url/--token/--api-key/--source 写在子命令后面；default=SUPPRESS 避免覆盖顶层解析结果
        sp.add_argument("--url", default=argparse.SUPPRESS, help="服务地址（覆盖 UNOTIFY_URL）")
        sp.add_argument("--token", default=argparse.SUPPRESS, help="来源 Token（uns_ 开头，覆盖 UNOTIFY_TOKEN）")
        sp.add_argument("--api-key", default=argparse.SUPPRESS, help="长期 API Key（unk_ 开头，覆盖 UNOTIFY_API_KEY）")
        sp.add_argument("--source", default=argparse.SUPPRESS, help="归属来源 slug（可选，仅 API Key 推送有效）")

    # ---- send
    p_send = sub.add_parser(
        "send",
        help="推送一条通知",
        description="推送一条通知到 POST /api/v1/notify。title 与 body 至少提供一个。",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_conn_args(p_send)
    p_send.add_argument("--source-name", default=argparse.SUPPRESS, help="本条消息覆盖展示的服务名称（覆盖 UNOTIFY_SOURCE_NAME）")
    p_send.add_argument(
        "--source-icon-svg-file",
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="读取本地 .svg 文件文本作为 source_icon_svg（≤4096 字符）",
    )
    p_send.add_argument("--source-color", default=argparse.SUPPRESS, help="本条消息覆盖展示的来源颜色 #RRGGBB（覆盖 UNOTIFY_SOURCE_COLOR）")
    p_send.add_argument("--title", help="通知标题（≤120 字符）")
    body_group = p_send.add_mutually_exclusive_group()
    body_group.add_argument("--body", help="通知正文（直接传字符串）")
    body_group.add_argument(
        "--body-file",
        metavar="PATH",
        help="从文件读取正文（UTF-8）；写 - 表示从标准输入读取。与 --body 互斥",
    )
    p_send.add_argument(
        "--format",
        choices=("text", "markdown", "html", "code", "image", "auto"),
        help="正文格式：text|markdown|html|code|image|auto（image 的 body 为图片 URL；auto 由服务端解析）",
    )
    p_send.add_argument(
        "--priority",
        type=_priority_value,
        metavar="{min,low,default,high,urgent,1..5}",
        help="优先级：min/low/default/high/urgent 或 1-5（省略用来源默认优先级）",
    )
    p_send.add_argument(
        "--tag",
        action="append",
        metavar="TAG",
        help="标签，可多次传入；也支持逗号分隔 --tag 验证码,github（最多 10 个）",
    )
    p_send.add_argument("--code", help="验证码/密钥原值（服务端会在无复制动作时自动加「复制验证码」）")
    p_send.add_argument(
        "--copy",
        action="append",
        metavar='"标签=值"',
        help='加一个「复制」按钮动作，可多次；写法 "标签=值" 或只写值（标签默认「复制验证码」），如 --copy 482913',
    )
    p_send.add_argument("--click", metavar="URL", help="点击通知打开的链接（仅 http/https）")
    p_send.add_argument("--dedup-key", metavar="KEY", help="去重键（≤64 字符）：同来源未过期消息原地更新，而不是新增一条")
    p_send.add_argument("--ttl", type=_int_value, metavar="SECONDS", help="存活秒数（60-2592000），到期自动清理")
    remind_group = p_send.add_mutually_exclusive_group()
    remind_group.add_argument(
        "--remind-at",
        metavar="ISO8601",
        help="定时提醒的绝对时间（UTC ISO8601，带 Z）；与 --remind-after-seconds / --remind-time 互斥",
    )
    remind_group.add_argument(
        "--remind-after-seconds",
        type=_int_value,
        metavar="SECONDS",
        help="相对当前时间 N 秒后提醒（1..2592000）；与 --remind-at / --remind-time 互斥",
    )
    remind_group.add_argument(
        "--remind-time",
        metavar="HH:MM",
        help="每天固定时刻提醒（HH:MM，如 09:00）；与 --remind-at / --remind-after-seconds 互斥",
    )
    p_send.add_argument("--json", action="store_true", help="把服务端响应原样以 JSON 打印到标准输出")

    # ---- ping
    p_ping = sub.add_parser(
        "ping",
        help="校验推送凭证（来源 Token / API Key）是否有效",
        description="调用 GET /api/v1/notify/ping 校验凭证与来源状态；失败退出码 1。",
    )
    add_conn_args(p_ping)
    p_ping.add_argument("--json", action="store_true", help="把服务端响应原样以 JSON 打印到标准输出")

    # ---- test
    p_test = sub.add_parser(
        "test",
        help="发送一条内置测试通知（Markdown + 验证码 123456）",
        description="发送标题为「%s」的 Markdown 测试通知，含加粗、列表、代码块与 code=123456。" % TEST_TITLE,
    )
    add_conn_args(p_test)
    p_test.add_argument("--json", action="store_true", help="把服务端响应原样以 JSON 打印到标准输出")

    return parser


def _err(message):
    sys.stderr.write(message.rstrip("\n") + "\n")


def _report_error(exc):
    """把 UnotifyError 以可读形式写到 stderr。"""
    if exc.status is None and not exc.code:
        _err("✗ %s" % exc.message)
        return
    line = "✗ 服务端返回错误：HTTP %s" % exc.status
    if exc.code:
        line += "（%s）" % exc.code
    line += "：%s" % exc.message
    _err(line)
    if exc.details:
        try:
            _err("  详情：%s" % json.dumps(exc.details, ensure_ascii=False))
        except (TypeError, ValueError):
            _err("  详情：%s" % exc.details)
    if exc.status == 401:
        _err("  提示：凭证无效或已被轮换/吊销。来源 Token 请到控制台「来源」页，API Key 请到「API Key」页重新获取。")
    elif exc.status == 403:
        _err("  提示：该来源已被停用，请到控制台「来源」页启用。")
    elif exc.status == 429:
        _err("  提示：触发限流（默认每来源每分钟 60 次），稍后重试。")
    elif exc.status == 413:
        _err("  提示：正文超过服务端上限（默认 65536 字节），请精简内容。")


def _build_send_payload(args):
    body = None
    if args.body_file is not None:
        if args.body_file == "-":
            body = sys.stdin.read()
        else:
            with open(args.body_file, "r", encoding="utf-8", errors="replace") as fp:
                body = fp.read()
    elif args.body is not None:
        body = args.body

    if not (args.title and args.title.strip()) and not (body and body.strip()):
        raise ValueError("--title 与 --body/--body-file 至少提供一个非空值（用 --help 查看示例）")

    payload = {}
    if args.title:
        payload["title"] = args.title
    if body is not None and body != "":
        payload["body"] = body
    if args.format:
        payload["format"] = args.format
    if args.priority is not None:
        payload["priority"] = args.priority
    tags = _split_tags(args.tag)
    if tags:
        payload["tags"] = tags
    if args.code:
        payload["code"] = str(args.code)
    actions = [parse_copy_arg(item) for item in (args.copy or [])]
    if len(actions) > 3:
        raise ValueError("--copy 最多 3 个（服务端 actions 上限为 3）")
    if actions:
        payload["actions"] = actions
    if args.click:
        payload["click_url"] = args.click
    if args.dedup_key:
        payload["dedup_key"] = args.dedup_key
    if args.ttl is not None:
        payload["ttl_seconds"] = args.ttl

    source_name = getattr(args, "source_name", None)
    if source_name:
        payload["source_name"] = source_name
    source_color = getattr(args, "source_color", None)
    if source_color:
        payload["source_color"] = source_color
    svg_file = getattr(args, "source_icon_svg_file", None)
    if svg_file is not None:
        with open(svg_file, "r", encoding="utf-8", errors="replace") as fp:
            svg_text = fp.read()
        if svg_text.strip():
            payload["source_icon_svg"] = svg_text

    remind_present = [
        ("remind_at", args.remind_at),
        ("remind_after_seconds", args.remind_after_seconds),
        ("remind_time", args.remind_time),
    ]
    remind_set = [(key, value) for key, value in remind_present if value is not None]
    if len(remind_set) > 1:
        raise ValueError("--remind-at / --remind-after-seconds / --remind-time 三者只能同时传一个")
    if args.remind_after_seconds is not None:
        if not (REMIND_SECONDS_MIN <= args.remind_after_seconds <= REMIND_SECONDS_MAX):
            raise ValueError(
                "--remind-after-seconds 必须在 %d..%d 之间" % (REMIND_SECONDS_MIN, REMIND_SECONDS_MAX)
            )
        payload["remind_after_seconds"] = args.remind_after_seconds
    if args.remind_time is not None:
        if not HHMM_RE.match(args.remind_time):
            raise ValueError("--remind-time 格式应为 HH:MM（如 09:00）")
        payload["remind_time"] = args.remind_time
    if args.remind_at:
        payload["remind_at"] = args.remind_at
    return payload


def _resolve_client(args):
    url = getattr(args, "url", None) or os.environ.get("UNOTIFY_URL", "")
    token = getattr(args, "token", None) or os.environ.get("UNOTIFY_TOKEN", "")
    api_key = getattr(args, "api_key", None) or os.environ.get("UNOTIFY_API_KEY", "")
    source = getattr(args, "source", None) or os.environ.get("UNOTIFY_SOURCE", "")
    source_name = getattr(args, "source_name", None) or os.environ.get("UNOTIFY_SOURCE_NAME") or None
    source_color = getattr(args, "source_color", None) or os.environ.get("UNOTIFY_SOURCE_COLOR") or None
    token = str(token or "").strip()
    api_key = str(api_key or "").strip()
    if not str(url).strip():
        raise ValueError(
            "缺少服务地址：请用 --url 传入，或设置环境变量 UNOTIFY_URL（如 https://notice.example.com）"
        )
    if token and api_key:
        raise ValueError("来源 Token 与 API Key 不能同时提供：请二选一（--token/--api-key 或对应环境变量）")
    if not token and not api_key:
        raise ValueError(
            "缺少推送凭证：请用 --token 或 --api-key 传入，或设置环境变量 UNOTIFY_TOKEN / UNOTIFY_API_KEY"
        )
    return UnotifyClient(
        url,
        token=token,
        api_key=api_key or None,
        source=source or None,
        source_name=source_name,
        source_color=source_color,
    )


def _print_send_result(resp, as_json):
    if as_json:
        print(json.dumps(resp, ensure_ascii=False, indent=2))
        return
    notify_at = resp.get("notify_at")
    notify_part = " notify_at=%s" % notify_at if notify_at else ""
    if resp.get("updated"):
        print("✓ 已推送（dedup_key 命中，已原地更新）  id=%s  seq=%s  updated_at=%s%s" % (
            resp.get("id"), resp.get("seq"), resp.get("updated_at"), notify_part))
    else:
        print("✓ 已推送  id=%s  seq=%s  created_at=%s%s" % (
            resp.get("id"), resp.get("seq"), resp.get("created_at"), notify_part))


def main(argv=None):
    """CLI 入口，返回进程退出码（0 成功，1 失败）。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        client = _resolve_client(args)
        if args.command == "send":
            payload = _build_send_payload(args)
            resp = client.send(**payload)
            _print_send_result(resp, args.json)
            return 0
        if args.command == "test":
            resp = client.send(**_test_payload())
            _print_send_result(resp, args.json)
            return 0
        if args.command == "ping":
            resp = client.ping()
            if args.json:
                print(json.dumps(resp, ensure_ascii=False, indent=2))
            else:
                source = resp.get("source") or {}
                print("✓ Token 有效 · 来源 #%s「%s」 slug=%s  enabled=%s" % (
                    source.get("id"), source.get("name"), source.get("slug"), source.get("enabled")))
            return 0
        parser.error("未知子命令：%r" % args.command)
    except ValueError as exc:
        _err("✗ %s" % exc)
        return 1
    except UnotifyError as exc:
        _report_error(exc)
        return 1
    except OSError as exc:  # 比如 --body-file 指向的文件不存在
        _err("✗ 读取文件失败：%s" % exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
