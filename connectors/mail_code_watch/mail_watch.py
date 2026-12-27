#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""万能通知 Universal Notice · 邮箱验证码连接器（纯标准库单文件）。

轮询 IMAP 邮箱（只读），发现新邮件后提取验证码并通过 POST /api/v1/notify 推送到手机。

用法：
    # 复制配置模板并填写（QQ / 163 邮箱要用「授权码」而不是登录密码；Gmail 用应用专用密码）
    cp connectors/mail_code_watch/config.example.env /etc/unotify-mailwatch.env
    set -a && . /etc/unotify-mailwatch.env && set +a

    python connectors/mail_code_watch/mail_watch.py --once --dry-run --verbose   # 试跑一轮，只打印不推送
    python connectors/mail_code_watch/mail_watch.py --once                        # 跑一轮
    python connectors/mail_code_watch/mail_watch.py                               # 常驻轮询

环境变量：
    IMAP_HOST           IMAP 服务器，如 imap.qq.com / imap.163.com / imap.gmail.com（必填）
    IMAP_PORT           IMAP SSL 端口，默认 993
    IMAP_USER           邮箱账号（必填）
    IMAP_PASS           邮箱授权码 / 应用专用密码（必填）
    IMAP_MAILBOX        监听的文件夹，默认 INBOX
    UNOTIFY_URL         万能通知服务地址，如 https://notice.example.com（必填）
    UNOTIFY_TOKEN       来源 Token（uns_ 开头，必填）
    POLL_SECONDS        轮询间隔秒数，默认 15
    STATE_PATH          状态库路径（SQLite），默认 ./mail_watch_state.db
    PUSH_NO_CODE        1=所有新邮件都推摘要；0（默认）=只推含验证码的邮件
    SEARCH_UNSEEN       1（默认）=除 UID 区间外，额外把 \Unseen 的未读邮件也纳入候选（防止漏信）；0=只按 UID
    VERBOSE             1=打印调试日志（等价于 --verbose）

退出码：0 正常；1 IMAP/网络/推送错误；2 配置错误。
"""

from __future__ import annotations

import argparse
import email
import html
import imaplib
import json
import os
import re
import signal
import socket
import sqlite3
import ssl
import sys
import time
import urllib.error
import urllib.request
from email.header import decode_header
from email.utils import parseaddr

VERSION = "1.0.0"
DEFAULT_POLL_SECONDS = 15    # 默认轮询间隔
RECONNECT_DELAY = 5          # IMAP 异常后重连前等待秒数
HTTP_TIMEOUT = 15            # 推送请求超时秒数
SUMMARY_LIMIT = 600          # 邮件原文摘要最大字数
CODE_TTL = 900               # 验证码消息在服务端的存活时间（秒）
NOCODE_TTL = 3600            # 无验证码摘要消息的存活时间（秒）

# ====================================================================== 验证码提取

# 中文关键词，或独立的英文关键词（前后不能紧贴其它英文字母，避免 postcode / decode 等误命中）
_KEYWORDS = (
    r"(?:验证码|校验码|动态码|确认码|安全码)"
    r"|(?<![A-Za-z])(?:verification\s*code|verify\s*code|verification\s*number|code|otp|passcode)(?![A-Za-z])"
)

# 关键词邻近：关键词 +（可选英文 is/are/was，如 "Your passcode is 4829"）+ 0~8 个非 ASCII 字母数字字符
# （空格、冒号、星号、中文、括号等）+ 4~8 位验证码（纯数字，或至少含一位数字的字母数字组合如 A1B2C3）
_ADJACENT_RE = re.compile(
    r"(?:" + _KEYWORDS + r")"
    r"(?:\s*(?:is|are|was)\b)?"
    r"[^0-9A-Za-z]{0,8}"
    r"([0-9]{4,8}|(?=[A-Za-z0-9]*[0-9])[A-Za-z0-9]{4,8})"
    r"(?![0-9A-Za-z])",
    re.IGNORECASE,
)

# 兜底：裸 6 位数字（仅当整段文本里出现验证码/code/otp 等关键词时才启用）
_BARE_SIX_RE = re.compile(r"(?<![0-9])[0-9]{6}(?![0-9])")
_BARE_HINT_RE = re.compile(
    r"验证码|校验码|动态码|确认码|(?<![A-Za-z])(?:verification\s*code|verify\s*code|code|otp|passcode)(?![A-Za-z])",
    re.IGNORECASE,
)


def _looks_like_date(value):
    """8 位纯数字且形如 YYYYMMDD 的合法日期 → 视为日期而不是验证码。"""
    if not value.isdigit() or len(value) != 8:
        return False
    year, month, day = int(value[:4]), int(value[4:6]), int(value[6:8])
    return 1900 <= year <= 2099 and 1 <= month <= 12 and 1 <= day <= 31


def _is_plausible_code(value):
    if not value:
        return False
    if value.isdigit() and _looks_like_date(value):
        return False
    if len(value) > 8:
        return False
    return True


def extract_code(text):
    """从文本（主题或正文）中提取验证码；找不到返回 None。

    规则（与 docs/02 契约 §5「验证码提取（客户端兜底）」保持一致，并放宽到 4~8 位）：
      1. 关键词邻近优先：验证码|校验码|动态码|确认码|verification code|verify code|code|otp|passcode
         之后 0~8 个非字母数字字符，紧跟 4~8 位数字或 4~8 位字母数字（如 A1B2C3）；
      2. 其次：整段文本含「验证码 / code / otp」等关键词时，取第一个独立的 6 位数字；
      3. 排除：8 位纯数字的 YYYYMMDD 日期、被更长数字/字母包裹的数字（如 10 位手机号、长订单号）。
    """
    if not text:
        return None
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")

    for match in _ADJACENT_RE.finditer(text):
        value = match.group(1)
        if _is_plausible_code(value):
            return value

    if _BARE_HINT_RE.search(text):
        for match in _BARE_SIX_RE.finditer(text):
            value = match.group(0)
            if _is_plausible_code(value) and not _looks_like_date(value):
                return value
    return None


# ====================================================================== 邮件解析

def decode_mime_header(value):
    """解码 MIME 头部（=?UTF-8?B?...?= / =?GBK?Q?...?= 等），失败逐级回退。"""
    if not value:
        return ""
    try:
        chunks = decode_header(value)
    except Exception:
        return str(value)
    out = []
    for chunk, charset in chunks:
        if isinstance(chunk, bytes):
            encodings = []
            if charset:
                encodings.append(str(charset))
            encodings += ["utf-8", "gb18030", "latin-1"]
            for enc in encodings:
                try:
                    out.append(chunk.decode(enc))
                    break
                except (LookupError, UnicodeDecodeError):
                    continue
            else:
                out.append(chunk.decode("utf-8", errors="replace"))
        else:
            out.append(str(chunk))
    return "".join(out)


def html_to_text(markup):
    """HTML 去标签转纯文本：去 script/style，块级元素换行，实体反转义。"""
    if not markup:
        return ""
    text = re.sub(r"(?is)<(script|style|head|title)[^>]*>.*?</\1\s*>", " ", markup)
    text = re.sub(r"(?i)<br\s*/?>|</p\s*>|</div\s*>|</tr\s*>|</li\s*>|</h[1-6]\s*>|</pre\s*>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ").replace("\u3000", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"[ ]*\n[ ]*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _decode_part(part):
    payload = part.get_payload(decode=True)
    if payload is None:
        payload = part.get_payload()
        if isinstance(payload, str):
            payload = payload.encode("utf-8", errors="replace")
        else:
            return ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def extract_body_text(msg):
    """提取邮件正文：multipart 递归；优先 text/plain，其次 text/html 去标签；忽略附件。"""
    plains, htmls = [], []
    for part in msg.walk():
        if part.is_multipart():
            continue
        disposition = (part.get_content_disposition() or "").lower()
        if disposition == "attachment":
            continue
        content_type = (part.get_content_type() or "").lower()
        if content_type == "text/plain":
            plains.append(_decode_part(part))
        elif content_type == "text/html":
            htmls.append(_decode_part(part))
    text = "\n".join(t.strip() for t in plains if t and t.strip())
    if text.strip():
        return text
    if htmls:
        return "\n".join(html_to_text(t) for t in htmls if t and t.strip()).strip()
    return ""


def summarize(text, limit=SUMMARY_LIMIT):
    """压缩空白后截断到 limit 字。"""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in (text or "").splitlines()]
    flat = "\n".join(line for line in lines if line)
    if len(flat) <= limit:
        return flat
    return flat[: max(1, limit - 1)].rstrip() + "…"


def parse_email(raw):
    """把原始邮件字节解析成 (subject, sender, body_text, message_id)。"""
    msg = email.message_from_bytes(raw)
    subject = decode_mime_header(msg.get("Subject") or "").strip()
    sender = decode_mime_header(msg.get("From") or "").strip()
    message_id = (msg.get("Message-ID") or "").strip().strip("<>").strip()
    body = extract_body_text(msg).strip()
    return subject, sender, body, message_id


# ====================================================================== 配置与状态

def _env_bool(env, key, default=False):
    raw = (env.get(key) or "").strip().lower()
    if raw == "":
        return default
    return raw in ("1", "true", "yes", "on")


class Config(object):
    """从环境变量读取配置（可注入 env 字典便于测试）。"""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.imap_host = (env.get("IMAP_HOST") or "").strip()
        self.imap_port = int((env.get("IMAP_PORT") or "993").strip() or "993")
        self.imap_user = (env.get("IMAP_USER") or "").strip()
        self.imap_pass = env.get("IMAP_PASS") or ""
        self.mailbox = (env.get("IMAP_MAILBOX") or "INBOX").strip() or "INBOX"
        self.unotify_url = (env.get("UNOTIFY_URL") or "").strip().rstrip("/")
        self.unotify_token = (env.get("UNOTIFY_TOKEN") or "").strip()
        self.poll_seconds = float((env.get("POLL_SECONDS") or str(DEFAULT_POLL_SECONDS)).strip() or "15")
        self.state_path = (env.get("STATE_PATH") or "./mail_watch_state.db").strip() or "./mail_watch_state.db"
        self.push_no_code = _env_bool(env, "PUSH_NO_CODE", False)
        self.search_unseen = _env_bool(env, "SEARCH_UNSEEN", True)
        self.verbose = _env_bool(env, "VERBOSE", False)

    def missing_required(self, need_unotify=True):
        missing = []
        for key, value in (("IMAP_HOST", self.imap_host), ("IMAP_USER", self.imap_user), ("IMAP_PASS", self.imap_pass)):
            if not value:
                missing.append(key)
        if need_unotify:
            for key, value in (("UNOTIFY_URL", self.unotify_url), ("UNOTIFY_TOKEN", self.unotify_token)):
                if not value:
                    missing.append(key)
        return missing


class NotifyError(Exception):
    """推送失败（HTTP 非 2xx 或连接错误）。"""

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def open_state(path):
    """打开（必要时创建）SQLite 状态库：state(key TEXT PRIMARY KEY, value TEXT)。"""
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()
    return conn


def get_state(conn, key, default=None):
    row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_state(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO state(key, value) VALUES(?, ?)", (key, str(value)))
    conn.commit()


# ====================================================================== IMAP

def connect_imap(cfg):
    """建立 IMAP SSL 连接，登录并只读选择邮箱（readonly=True，不会改动已读/未读状态）。"""
    context = ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(cfg.imap_host, cfg.imap_port, ssl_context=context)
    try:
        imap.login(cfg.imap_user, cfg.imap_pass)
        status, data = imap.select(cfg.mailbox, readonly=True)
        if status != "OK":
            raise imaplib.IMAP4.error("SELECT %s 失败：%r" % (cfg.mailbox, data))
    except Exception:
        try:
            imap.logout()
        except Exception:
            pass
        raise
    return imap


def _parse_uids(data):
    uids = set()
    for chunk in data or []:
        if chunk is None:
            continue
        if isinstance(chunk, bytes):
            chunk = chunk.decode("ascii", "ignore")
        for token in str(chunk).split():
            if token.isdigit():
                uids.add(int(token))
    return sorted(uids)


def search_candidate_uids(imap, last_uid, search_unseen=True):
    """返回 UID > last_uid 的候选邮件 UID（升序）。

    主路径：UID SEARCH UID <last_uid+1>:*（RFC 3501：n 大于最大 UID 时会返回最大 UID，
    所以必须按 > last_uid 再过滤一次）。
    可选（SEARCH_UNSEEN=1）：再把 \\Unseen 的未读邮件并集进来，避免用户刚在手机上读过就被漏掉。
    """
    candidates = set()
    status, data = imap.uid("search", None, "UID %d:*" % (last_uid + 1))
    if status == "OK":
        candidates.update(uid for uid in _parse_uids(data) if uid > last_uid)
    if search_unseen:
        status, data = imap.uid("search", None, "UNSEEN")
        if status == "OK":
            candidates.update(uid for uid in _parse_uids(data) if uid > last_uid)
    return sorted(candidates)


def fetch_raw(imap, uid):
    """UID FETCH (RFC822) 取回整封邮件原始字节；失败返回 None。"""
    status, data = imap.uid("fetch", str(uid), "(RFC822)")
    if status != "OK" or not data:
        return None
    for item in data:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray)):
            return bytes(item[1])
    return None


def max_existing_uid(imap):
    status, data = imap.uid("search", None, "ALL")
    if status != "OK":
        raise imaplib.IMAP4.error("UID SEARCH ALL 失败：%r" % (data,))
    uids = _parse_uids(data)
    return max(uids) if uids else 0


# ====================================================================== 推送

def push_notify(cfg, payload, timeout=HTTP_TIMEOUT):
    """POST /api/v1/notify（Authorization: Bearer uns_xxx），返回解析后的 JSON。"""
    url = cfg.unotify_url.rstrip("/") + "/api/v1/notify"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": "Bearer %s" % cfg.unotify_token,
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": "unotify-mail-watch/%s" % VERSION,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raw = b""
        try:
            raw = exc.read()
        except Exception:
            pass
        code, message = None, None
        text = raw.decode("utf-8", "replace").strip() if raw else ""
        try:
            err = json.loads(text).get("error") if text else None
            if isinstance(err, dict):
                code, message = err.get("code"), err.get("message")
        except (ValueError, AttributeError):
            pass
        raise NotifyError(
            "推送失败 HTTP %s%s：%s" % (exc.code, " (%s)" % code if code else "", message or text[:200] or "无响应体"),
            status=exc.code, code=code,
        )
    except urllib.error.URLError as exc:
        raise NotifyError("无法连接万能通知服务 %s：%s" % (cfg.unotify_url, exc.reason))
    except (TimeoutError, OSError) as exc:
        raise NotifyError("推送请求异常（%s）" % exc)
    text = raw.decode("utf-8", "replace") if raw else ""
    try:
        return json.loads(text) if text else {}
    except ValueError:
        return {"raw": text}


def _display_sender(sender):
    name, addr = parseaddr(sender or "")
    name = name.strip()
    addr = addr.strip()
    if name and addr:
        return name, "%s <%s>" % (name, addr)
    if addr:
        return addr, addr
    return (sender or "未知发件人").strip()[:60] or "未知发件人"


def build_payload(subject, sender, body, code, message_id, uid, cfg):
    """构造推送体。命中验证码 → 高优先级 + 复制按钮 + code；否则（PUSH_NO_CODE=1）推摘要。"""
    display, sender_line = _display_sender(sender)
    subject_line = subject.strip() or "(无主题)"
    summary = summarize(body, SUMMARY_LIMIT) or "(正文为空)"
    quoted = "> " + summary.replace("\n", "\n> ")

    # 服务端 dedup_key ≤ 64 字符；Message-ID 超长时截断（同来源内足够唯一）
    raw_key = (message_id or "").strip().strip("<>").strip() or ("uid-%s-%s" % (uid, cfg.mailbox))
    dedup_key = ("mail:%s" % raw_key)[:64]

    if code:
        title = ("📧 邮箱验证码 · %s" % display)[:120]
        body_md = (
            "**发件人**：%s\n\n"
            "**主题**：%s\n\n"
            "**验证码**（点击通知上的「复制验证码」即可复制，%d 分钟内有效）\n\n"
            "```\n%s\n```\n\n"
            "**原文摘要**\n\n%s"
            % (sender_line, subject_line, CODE_TTL // 60, code, quoted)
        )
        return {
            "title": title,
            "body": body_md,
            "format": "markdown",
            "priority": "high",
            "tags": ["邮箱", "验证码"],
            "code": str(code),
            "actions": [{"type": "copy", "label": "复制验证码", "value": str(code)}],
            "dedup_key": dedup_key,
            "ttl_seconds": CODE_TTL,
        }

    title = ("📧 新邮件 · %s" % display)[:120]
    body_md = (
        "**发件人**：%s\n\n"
        "**主题**：%s\n\n"
        "**摘要**（未检测到验证码，PUSH_NO_CODE=1 时推送）\n\n%s"
        % (sender_line, subject_line, quoted)
    )
    return {
        "title": title,
        "body": body_md,
        "format": "markdown",
        "priority": "default",
        "tags": ["邮箱"],
        "dedup_key": dedup_key,
        "ttl_seconds": NOCODE_TTL,
    }


def _log(message):
    sys.stdout.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stdout.flush()


# ====================================================================== 核心轮询

def poll_once(imap, conn, cfg, dry_run=False, verbose=False, push_fn=None):
    """跑一轮：取新邮件 → 提取验证码 → 推送。返回本轮推送（或 dry-run 下将推送）的条数。

    - 首次运行（state 里没有 last_uid）：只记录当前最新 UID，不回推历史邮件；
    - 每成功处理一封就推进 last_uid（并记录 message_id 防重复）；推送失败则停在该封，下一轮重试；
    - dry-run：只打印 payload，不推送、不修改状态。
    """
    push_fn = push_fn or push_notify
    last_uid_raw = get_state(conn, "last_uid")
    if last_uid_raw is None:
        latest = max_existing_uid(imap)
        if dry_run:
            _log("首次运行（dry-run）：当前邮箱最新 UID=%d，正式运行时会从它之后开始监听，不回推历史邮件" % latest)
            return 0
        set_state(conn, "last_uid", str(latest))
        _log("首次运行：记录当前最新 UID=%d，之后只处理更新的邮件（不回推历史）" % latest)
        return 0

    last_uid = int(last_uid_raw)
    candidates = search_candidate_uids(imap, last_uid, search_unseen=cfg.search_unseen)
    last_message_id = get_state(conn, "message_id", "") or ""
    if verbose:
        _log("last_uid=%d，候选新邮件 %d 封：%s" % (last_uid, len(candidates), candidates))

    handled = 0
    for uid in candidates:
        raw = fetch_raw(imap, uid)
        if raw is None:
            _log("UID %d 取信失败（可能已被删除/移动），跳过并推进游标" % uid)
            if not dry_run:
                set_state(conn, "last_uid", str(uid))
            continue

        subject, sender, body, message_id = parse_email(raw)
        if verbose:
            _log("UID %d 主题=%r 发件人=%r message_id=%r 正文 %d 字"
                 % (uid, subject, sender, message_id, len(body)))

        if message_id and message_id == last_message_id:
            _log("UID %d 与上次处理的 Message-ID 相同（%s），跳过重复推送" % (uid, message_id))
            if not dry_run:
                set_state(conn, "last_uid", str(uid))
            continue

        # 先看主题，再看正文（很多验证码邮件把「482913 是您的验证码」写在主题里）
        code = extract_code(subject) or extract_code(body)

        if not code and not cfg.push_no_code:
            if verbose:
                _log("UID %d 未检测到验证码，且 PUSH_NO_CODE=0，忽略" % uid)
            if not dry_run:
                set_state(conn, "last_uid", str(uid))
                if message_id:
                    set_state(conn, "message_id", message_id)
            continue

        payload = build_payload(subject, sender, body, code, message_id, uid, cfg)

        if dry_run:
            handled += 1
            _log("—— dry-run：将推送 UID %d ——" % uid)
            print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
            continue

        try:
            result = push_fn(cfg, payload)
        except NotifyError as exc:
            _log("UID %d 推送失败：%s；保持游标不动，下一轮重试" % (uid, exc))
            raise

        handled += 1
        _log("✓ UID %d %s seq=%s id=%s（%s）" % (
            uid, "验证码 " + code if code else "新邮件摘要",
            result.get("seq"), result.get("id"),
            "dedup 原地更新" if result.get("updated") else "新建"))
        set_state(conn, "last_uid", str(uid))
        if message_id:
            set_state(conn, "message_id", message_id)
            last_message_id = message_id

    return handled


# ====================================================================== 主循环与 CLI

def run_forever(cfg, dry_run=False, verbose=False):
    """常驻轮询：IMAP 异常 → 关闭、等 5 秒、重连；SIGINT 优雅退出。"""
    _log("启动：IMAP %s:%d 邮箱 %s（只读）· 每 %gs 轮询 · PUSH_NO_CODE=%s SEARCH_UNSEEN=%s%s"
         % (cfg.imap_host, cfg.imap_port, cfg.mailbox, cfg.poll_seconds,
            int(cfg.push_no_code), int(cfg.search_unseen), " · dry-run" if dry_run else ""))
    imap = None
    try:
        while True:
            try:
                if imap is None:
                    imap = connect_imap(cfg)
                    _log("IMAP 已连接并登录（只读选择 %s），状态库 %s" % (cfg.mailbox, cfg.state_path))
                conn = open_state(cfg.state_path)
                try:
                    poll_once(imap, conn, cfg, dry_run=dry_run, verbose=verbose)
                finally:
                    conn.close()
                time.sleep(cfg.poll_seconds)
            except NotifyError as exc:
                _log("推送失败：%s；%g 秒后重试" % (exc, cfg.poll_seconds))
                time.sleep(cfg.poll_seconds)
            except (imaplib.IMAP4.error, ssl.SSLError, socket.timeout, TimeoutError, OSError, sqlite3.Error) as exc:
                _log("IMAP/网络异常：%r；%d 秒后重连" % (exc, RECONNECT_DELAY))
                if imap is not None:
                    try:
                        imap.logout()
                    except Exception:
                        pass
                    imap = None
                time.sleep(RECONNECT_DELAY)
    except KeyboardInterrupt:
        _log("收到中断信号（SIGINT），退出")
    finally:
        if imap is not None:
            try:
                imap.logout()
            except Exception:
                pass
    return 0


def run_once(cfg, dry_run=False, verbose=False):
    imap = None
    try:
        imap = connect_imap(cfg)
        _log("IMAP 已连接（只读），开始处理一轮%s" % ("（dry-run）" if dry_run else ""))
        conn = open_state(cfg.state_path)
        try:
            count = poll_once(imap, conn, cfg, dry_run=dry_run, verbose=verbose)
        finally:
            conn.close()
        _log("本轮完成：%s %d 条%s" % ("将推送" if dry_run else "已推送", count, "（dry-run 未改状态）" if dry_run else ""))
        return 0
    except NotifyError as exc:
        sys.stderr.write("✗ 推送失败：%s\n" % exc)
        return 1
    except (imaplib.IMAP4.error, ssl.SSLError, socket.timeout, TimeoutError, OSError, sqlite3.Error) as exc:
        sys.stderr.write("✗ 运行失败：%r\n" % (exc,))
        sys.stderr.write("  请检查 IMAP_HOST/IMAP_PORT/IMAP_USER/IMAP_PASS（QQ、163 需用授权码；Gmail 需应用专用密码）"
                         "以及邮箱是否开启 IMAP 服务、网络是否可达。\n")
        return 1
    finally:
        if imap is not None:
            try:
                imap.logout()
            except Exception:
                pass


def build_parser():
    parser = argparse.ArgumentParser(
        prog="mail_watch.py",
        description="万能通知 · 邮箱验证码连接器：轮询 IMAP 邮箱（只读），提取验证码并推送到手机。配置全部来自环境变量（见 config.example.env）。",
        epilog=(
            "示例：\n"
            "  python mail_watch.py --once --dry-run --verbose   # 试跑一轮，只打印将推送的内容，不改状态、不发请求\n"
            "  python mail_watch.py --once                       # 处理一轮后退出（可配 cron）\n"
            "  python mail_watch.py                              # 常驻运行（systemd 示例见 README.md）\n"
            "\n"
            "环境变量（模板见 connectors/mail_code_watch/config.example.env）：\n"
            "  IMAP_HOST / IMAP_PORT(993) / IMAP_USER / IMAP_PASS   邮箱 IMAP 账号；QQ、163 的 IMAP_PASS 是「授权码」不是登录密码，Gmail 用应用专用密码\n"
            "  IMAP_MAILBOX(INBOX)                                  监听的文件夹\n"
            "  UNOTIFY_URL / UNOTIFY_TOKEN                          万能通知服务地址与来源 Token（uns_ 开头）\n"
            "  POLL_SECONDS(15) / STATE_PATH(./mail_watch_state.db) 轮询间隔与状态库路径\n"
            "  PUSH_NO_CODE(0)                                      1=所有新邮件都推摘要；0=只推含验证码的邮件\n"
            "  SEARCH_UNSEEN(1)                                     1=除 UID 区间外，额外把未读邮件（Unseen）并入候选\n"
            "  VERBOSE(0)                                           1=输出调试日志\n"
            "\n"
            "首次运行只记录当前邮箱最新 UID，不会把历史邮件推一遍；之后只处理更新的邮件。\n"
            "邮箱选择为只读模式（readonly=True），连接器不会改动邮件的已读/未读标记。\n"
            "退出码：0 正常；1 IMAP/网络错误；2 配置缺失。\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--once", action="store_true", help="只跑一轮就退出（配合 cron / 调试）")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要推送的 JSON，不推送、不修改状态库")
    parser.add_argument("--verbose", action="store_true", help="打印调试日志（候选 UID、解析结果等）")
    parser.add_argument("--version", action="version", version="mail_watch.py %s" % VERSION)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    cfg = Config()
    verbose = bool(args.verbose or cfg.verbose)

    missing = cfg.missing_required(need_unotify=not args.dry_run)
    if missing:
        sys.stderr.write("✗ 配置缺失：%s\n" % ", ".join(missing))
        sys.stderr.write("  请参考 connectors/mail_code_watch/config.example.env 设置环境变量后再运行。\n")
        if "IMAP_HOST" in missing or "IMAP_USER" in missing or "IMAP_PASS" in missing:
            sys.stderr.write("  提示：QQ 邮箱（imap.qq.com）/ 163 邮箱（imap.163.com）的 IMAP_PASS 是「授权码」而不是登录密码；"
                             "Gmail（imap.gmail.com）需使用应用专用密码。\n")
        return 2
    if cfg.poll_seconds <= 0:
        sys.stderr.write("✗ 配置错误：POLL_SECONDS 必须大于 0，当前为 %r\n" % cfg.poll_seconds)
        return 2

    def _on_sigint(signum, frame):  # noqa: ARG001
        raise KeyboardInterrupt()

    try:
        signal.signal(signal.SIGINT, _on_sigint)
    except (ValueError, OSError):
        pass

    try:
        if args.once:
            return run_once(cfg, dry_run=args.dry_run, verbose=verbose)
        return run_forever(cfg, dry_run=args.dry_run, verbose=verbose)
    except KeyboardInterrupt:
        _log("收到中断信号（SIGINT），退出")
        return 0


if __name__ == "__main__":
    sys.exit(main())
