#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mail_watch.py 的单元测试：验证码提取、邮件解析、payload 构造、UID 追踪轮询。

运行：
    python -m unittest discover -s connectors/mail_code_watch/tests -p "test_*.py" -v
"""

import base64
import email
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
CONNECTOR_DIR = os.path.dirname(TESTS_DIR)
if CONNECTOR_DIR not in sys.path:
    sys.path.insert(0, CONNECTOR_DIR)

import mail_watch  # noqa: E402
from mail_watch import (  # noqa: E402
    Config, NotifyError, build_payload, decode_mime_header, extract_body_text, extract_code,
    html_to_text, parse_email, poll_once, summarize,
)


# ---------------------------------------------------------------------- 测试工具
def make_raw(subject, sender="Service <noreply@example.com>", body="", html_body=None,
             message_id="<msg-1@example.com>", charset="utf-8"):
    """构造一封原始邮件（multipart/alternative 当提供 html_body 时），返回 bytes。"""
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    if message_id:
        msg["Message-ID"] = message_id
    if html_body is None:
        msg.set_content(body, charset=charset)
    else:
        msg.set_content(body or "", charset=charset)
        msg.add_alternative(html_body, subtype="html", charset=charset)
    return msg.as_bytes()


def make_gbk_raw(subject, body, charset="gb2312"):
    """手工构造 GBK 编码的邮件（Subject 用 RFC2047 =?gbk?B?..?=，正文 base64）。"""
    enc_subject = "=?%s?B?%s?=" % (charset, base64.b64encode(subject.encode(charset)).decode("ascii"))
    enc_body = base64.b64encode(body.encode(charset)).decode("ascii")
    raw = (
        "From: =?%s?B?%s?= <bank@example.com>\r\n"
        "To: me@example.com\r\n"
        "Subject: %s\r\n"
        "Message-ID: <gbk-1@example.com>\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=%s\r\n"
        "Content-Transfer-Encoding: base64\r\n"
        "\r\n"
        "%s\r\n"
    ) % (charset, base64.b64encode("某某银行".encode(charset)).decode("ascii"), enc_subject, charset, enc_body)
    return raw.encode("ascii")


class FakeIMAP(object):
    """最小 IMAP 桩：实现 uid("search"...) 与 uid("fetch"...) 的真实调用形态。"""

    def __init__(self, messages, unseen=None):
        self.messages = dict(messages)          # uid(int) -> raw bytes
        self.unseen = set(unseen) if unseen is not None else set(self.messages)
        self.fetched = []
        self.search_calls = []

    def uid(self, command, *args):
        cmd = str(command).lower()
        if cmd == "search":
            criteria = " ".join(str(a) for a in args if a is not None).strip()
            self.search_calls.append(criteria)
            upper = criteria.upper()
            if upper == "ALL":
                uids = sorted(self.messages)
            elif upper == "UNSEEN":
                uids = sorted(u for u in self.unseen if u in self.messages)
            elif upper.startswith("UID "):
                low = int(criteria.split()[1].split(":")[0])
                uids = [u for u in sorted(self.messages) if u >= low]
                if not uids and self.messages:
                    # RFC 3501：n:* 且 n 大于最大 UID 时，返回最大 UID 作为哨兵，由调用方按 > last_uid 过滤
                    uids = [max(self.messages)]
            else:
                uids = []
            return "OK", [" ".join(str(u) for u in uids).encode("ascii")]
        if cmd == "fetch":
            uid = int(args[0])
            self.fetched.append(uid)
            raw = self.messages.get(uid)
            if raw is None:
                return "NO", [None]
            return "OK", [(b"1 (RFC822 {%d}" % len(raw), raw)]
        raise AssertionError("FakeIMAP 不支持的 uid 命令：%r %r" % (command, args))


class BaseConnectorTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.state_path = os.path.join(self.tmpdir.name, "state.db")
        self.conn = mail_watch.open_state(self.state_path)

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def make_cfg(self, env=None):
        base = {
            "IMAP_HOST": "imap.example.com",
            "IMAP_PORT": "993",
            "IMAP_USER": "me@example.com",
            "IMAP_PASS": "auth-code",
            "UNOTIFY_URL": "https://notice.example.com/",
            "UNOTIFY_TOKEN": "uns_test_token",
        }
        if env:
            base.update(env)
        return Config(env=base)

    def quiet_poll(self, *args, **kwargs):
        buf = io.StringIO()
        with redirect_stdout(buf):
            result = poll_once(*args, **kwargs)
        return result, buf.getvalue()


# ====================================================================== extract_code
class ExtractCodeTests(unittest.TestCase):
    """extract_code 的规则：关键词邻近优先、裸 6 位兜底、排除日期/长数字/金额。"""

    def test_01_chinese_common_sentence(self):
        self.assertEqual(
            extract_code("尊敬的用户，您的验证码是 482913，10 分钟内有效。请勿泄露给他人。"), "482913")

    def test_02_chinese_fullwidth_colon_and_space(self):
        self.assertEqual(extract_code("【某某】验证码： 839201"), "839201")

    def test_03_chinese_wei_and_multiple_spaces(self):
        self.assertEqual(extract_code("您的登录验证码为  667788，请于 5 分钟内输入。"), "667788")

    def test_04_english_verification_code_is(self):
        self.assertEqual(
            extract_code("Your verification code is 482913. It expires in 10 minutes."), "482913")

    def test_05_english_verify_code_colon(self):
        self.assertEqual(extract_code("Verify code: 9182"), "9182")

    def test_06_english_otp(self):
        self.assertEqual(extract_code("Your OTP is 839201. Do not share it."), "839201")

    def test_07_english_passcode_and_bold_markers(self):
        self.assertEqual(extract_code("Your passcode is **4829** for login."), "4829")

    def test_08_alphanumeric_code_english(self):
        self.assertEqual(extract_code("Use code: A1B2C3 to sign in"), "A1B2C3")

    def test_09_alphanumeric_code_chinese(self):
        self.assertEqual(extract_code("您的验证码：G7K9M2，5 分钟内有效"), "G7K9M2")

    def test_10_four_digit_code(self):
        self.assertEqual(extract_code("动态码 5566（请勿转发）"), "5566")

    def test_11_html_with_nbsp_and_tags(self):
        markup = '<div style="font-size:14px"><p>您的验证码是&nbsp;<b>482913</b>&nbsp;，10分钟内有效</p></div>'
        text = html_to_text(markup)
        self.assertIn("482913", text)
        self.assertEqual(extract_code(text), "482913")

    def test_12_html_entity_encoded_digits(self):
        # &#52; = '4' 等实体由 html.unescape 还原
        markup = "<p>验证码：&#56;&#51;&#57;&#50;&#48;&#49;</p>"
        self.assertEqual(extract_code(html_to_text(markup)), "839201")

    def test_13_code_only_in_subject(self):
        # 主题里「先数字后验证码」，相邻规则不成立，靠「含关键词则取独立 6 位数字」兜底
        self.assertEqual(extract_code("【GitHub】482913 是您的 GitHub 验证码"), "482913")

    def test_14_order_number_and_code_coexist_prefers_keyword_adjacent(self):
        self.assertEqual(extract_code("订单号 998877 已支付，验证码 445566，请妥善保管"), "445566")

    def test_15_no_code_order_number_and_amount(self):
        text = "您的订单 20241227001 已发货，金额 ¥128.00，感谢购买。"
        self.assertIsNone(extract_code(text))

    def test_16_no_code_payment_amount(self):
        self.assertIsNone(extract_code("支付成功，扣款 1234.56 元，余额 88.00 元。"))

    def test_17_no_code_phone_number_not_matched(self):
        self.assertIsNone(extract_code("客服电话 4008123456，工作日 9:00-18:00。"))

    def test_18_eight_digit_date_excluded(self):
        self.assertIsNone(extract_code("验证码 20241227"))  # YYYYMMDD 日期，不是验证码
        self.assertIsNone(extract_code("您的验证码已发送，日期 20241227"))

    def test_19_date_then_real_code(self):
        self.assertEqual(extract_code("有效期至 20241227，本次验证码 554433"), "554433")

    def test_20_too_long_digits_excluded(self):
        self.assertIsNone(extract_code("验证码 1234567890"))   # 10 位，不是 4~8 位验证码
        self.assertIsNone(extract_code("validation code: 1234567890123"))

    def test_21_keyword_within_english_word_not_triggered(self):
        # postcode / decode 中的 "code" 不是关键词
        self.assertIsNone(extract_code("postcode: 200000"))
        self.assertIsNone(extract_code("decode 482913 failed"))

    def test_22_keyword_far_from_digits_or_no_digits(self):
        self.assertIsNone(extract_code("验证码已发送至您的邮箱，10 分钟内有效，请注意查收。"))
        self.assertIsNone(extract_code("您的验证码已过期，请重新获取。"))

    def test_23_empty_and_none(self):
        self.assertIsNone(extract_code(""))
        self.assertIsNone(extract_code(None))
        self.assertIsNone(extract_code("Hello world, nothing here."))
        self.assertEqual(extract_code(None), None)

    def test_24_bytes_input(self):
        self.assertEqual(extract_code("验证码 482913".encode("utf-8")), "482913")

    def test_25_script_and_style_removed_before_extract(self):
        markup = "<style>.c{color:#482913}</style><script>var code=998877;</script><p>您的验证码是 120034</p>"
        self.assertEqual(extract_code(html_to_text(markup)), "120034")

    def test_26_word_boundary_with_chinese_digits(self):
        # 中文紧贴数字（「验证码482913」）：数字前没有 \b，靠零宽断言仍能命中
        self.assertEqual(extract_code("验证码482913有效"), "482913")

    def test_27_verification_number_variant(self):
        self.assertEqual(extract_code("Verification number: 774411"), "774411")


# ====================================================================== 邮件解析
class EmailParsingTests(unittest.TestCase):

    def test_decode_mime_header_utf8_base64(self):
        encoded = "=?UTF-8?B?%s?=" % base64.b64encode("您的验证码是 482913".encode("utf-8")).decode("ascii")
        self.assertEqual(decode_mime_header(encoded), "您的验证码是 482913")
        self.assertEqual(decode_mime_header(""), "")
        self.assertEqual(decode_mime_header("plain subject"), "plain subject")

    def test_decode_mime_header_gbk(self):
        encoded = "=?gb2312?B?%s?=" % base64.b64encode("银行通知".encode("gb2312")).decode("ascii")
        self.assertEqual(decode_mime_header(encoded), "银行通知")

    def test_html_to_text_basic(self):
        text = html_to_text("<p>第一行</p><br/><p>第二行 &amp; <b>加粗</b>&nbsp;结束</p>")
        self.assertIn("第一行", text)
        self.assertIn("第二行 & 加粗", text)
        self.assertIn("结束", text)
        self.assertNotIn("<", text)

    def test_parse_plain_email(self):
        raw = make_raw("您的登录验证码", "GitHub <noreply@github.com>",
                       "Hi,\n您的验证码是 482913，10 分钟内有效。\n", message_id="<abc123@github.com>")
        subject, sender, body, message_id = parse_email(raw)
        self.assertEqual(subject, "您的登录验证码")
        self.assertIn("noreply@github.com", sender)
        self.assertIn("482913", body)
        self.assertEqual(message_id, "abc123@github.com")
        self.assertEqual(extract_code(body), "482913")

    def test_parse_multipart_prefers_plain_over_html(self):
        raw = make_raw("周报", "bot@example.com",
                       "纯文本版：您的验证码是 112233",
                       html_body="<html><body><p>HTML 版：您的验证码是 999888</p></body></html>")
        subject, sender, body, _ = parse_email(raw)
        self.assertEqual(subject, "周报")
        self.assertIn("纯文本版", body)
        self.assertNotIn("<p>", body)
        self.assertEqual(extract_code(body), "112233")

    def test_parse_html_only_email(self):
        raw = make_raw("HTML only", "bot@example.com", "",
                       html_body="<html><head><style>p{color:red}</style></head><body><div>您的验证码是&nbsp;<strong>556677</strong></div></body></html>")
        subject, sender, body, _ = parse_email(raw)
        self.assertNotIn("<strong>", body)
        self.assertNotIn("color:red", body)
        self.assertEqual(extract_code(body), "556677")

    def test_parse_gbk_email(self):
        raw = make_gbk_raw("某某银行登录验证码", "尊敬的客户，您的验证码是 135790，请勿告诉他人。")
        subject, sender, body, message_id = parse_email(raw)
        self.assertEqual(subject, "某某银行登录验证码")
        self.assertIn("某某银行", sender)
        self.assertIn("135790", body)
        self.assertEqual(message_id, "gbk-1@example.com")
        self.assertEqual(extract_code(body), "135790")

    def test_attachment_ignored(self):
        from email.message import EmailMessage
        msg = EmailMessage()
        msg["Subject"] = "对账单"
        msg["From"] = "bank@example.com"
        msg["Message-ID"] = "<att-1@example.com>"
        msg.set_content("正文：本月无验证码，请查收附件。")
        msg.add_attachment("验证码 999999 in attachment".encode("utf-8") * 10,
                           maintype="text", subtype="plain", filename="a.txt")
        subject, sender, body, _ = parse_email(msg.as_bytes())
        self.assertEqual(subject, "对账单")
        self.assertNotIn("999999", body)
        self.assertIsNone(extract_code(body))

    def test_summarize_truncates(self):
        long_text = "字" * 2000
        summary = summarize(long_text)
        self.assertLessEqual(len(summary), 600)
        self.assertTrue(summary.endswith("…"))
        self.assertEqual(summarize("  短\n\n文本  "), "短\n文本")


# ====================================================================== payload
class BuildPayloadTests(unittest.TestCase):

    def make_cfg(self):
        return Config(env={"IMAP_HOST": "imap.example.com", "IMAP_USER": "u", "IMAP_PASS": "p",
                           "UNOTIFY_URL": "https://notice.example.com", "UNOTIFY_TOKEN": "uns_x"})

    def test_code_payload(self):
        raw = make_raw("GitHub 登录验证码", "GitHub <noreply@github.com>",
                       "您的验证码是 482913，10 分钟内有效。\n\n如果这不是您本人的操作，请忽略本邮件。" * 3,
                       message_id="<xyz.123@github.com>")
        subject, sender, body, message_id = parse_email(raw)
        payload = build_payload(subject, sender, body, "482913", message_id, 42, self.make_cfg())

        self.assertEqual(payload["title"], "📧 邮箱验证码 · GitHub")
        self.assertEqual(payload["format"], "markdown")
        self.assertEqual(payload["priority"], "high")
        self.assertEqual(payload["tags"], ["邮箱", "验证码"])
        self.assertEqual(payload["code"], "482913")
        self.assertEqual(payload["actions"], [{"type": "copy", "label": "复制验证码", "value": "482913"}])
        self.assertEqual(payload["dedup_key"], "mail:xyz.123@github.com")
        self.assertEqual(payload["ttl_seconds"], 900)
        self.assertIn("**发件人**：GitHub <noreply@github.com>", payload["body"])
        self.assertIn("**主题**：GitHub 登录验证码", payload["body"])
        self.assertIn("```\n482913\n```", payload["body"])
        self.assertIn("**原文摘要**", payload["body"])
        self.assertIn("> 您的验证码是 482913", payload["body"])
        # 正文摘要 ≤ 600 字
        summary_part = payload["body"].split("**原文摘要**", 1)[1].strip()
        self.assertLessEqual(len(summary_part.replace("> ", "")), 610)

    def test_code_payload_long_body_is_truncated(self):
        payload = build_payload("主题", "a@b.com", "验证码 482913。" + "很长的正文" * 500, "482913",
                                "<m@x>", 1, self.make_cfg())
        self.assertIn("…", payload["body"])
        self.assertLess(len(payload["body"]), 1200)

    def test_no_code_payload(self):
        payload = build_payload("本周更新", "News <news@example.com>", "本周发布了 3 个新功能。",
                                None, "<news-1@example.com>", 7, self.make_cfg())
        self.assertEqual(payload["title"], "📧 新邮件 · News")
        self.assertEqual(payload["priority"], "default")
        self.assertEqual(payload["tags"], ["邮箱"])
        self.assertEqual(payload["format"], "markdown")
        self.assertEqual(payload["dedup_key"], "mail:news-1@example.com")
        self.assertNotIn("code", payload)
        self.assertNotIn("actions", payload)
        self.assertIn("**摘要**", payload["body"])
        self.assertIn("> 本周发布了 3 个新功能。", payload["body"])

    def test_dedup_key_truncated_to_64_and_fallback_without_message_id(self):
        long_id = "x" * 100
        payload = build_payload("s", "a@b.com", "b", "111111", long_id, 9, self.make_cfg())
        self.assertEqual(len(payload["dedup_key"]), 64)
        self.assertTrue(payload["dedup_key"].startswith("mail:xxxx"))
        payload2 = build_payload("s", "a@b.com", "b", "111111", "", 9, self.make_cfg())
        self.assertEqual(payload2["dedup_key"], "mail:uid-9-INBOX")

    def test_sender_without_display_name(self):
        payload = build_payload("s", "plain@example.com", "验证码 123456", "123456", "<p@x>", 1, self.make_cfg())
        self.assertEqual(payload["title"], "📧 邮箱验证码 · plain@example.com")


# ====================================================================== poll_once
class PollOnceTests(BaseConnectorTestCase):

    def test_first_run_records_max_uid_without_backfill(self):
        imap = FakeIMAP({10: make_raw("旧邮件", body="旧验证码 111111", message_id="<old@x>"),
                         20: make_raw("旧邮件2", body="旧验证码 222222", message_id="<old2@x>")})
        cfg = self.make_cfg()
        pushed = []
        count, out = self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 1})
        self.assertEqual(count, 0)
        self.assertEqual(pushed, [])
        self.assertEqual(imap.fetched, [])
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "20")
        self.assertIn("首次运行", out)
        self.assertIn("UID=20", out)

    def test_second_poll_pushes_only_newer_mail(self):
        imap = FakeIMAP({10: make_raw("旧邮件", body="验证码 111111", message_id="<old@x>")})
        cfg = self.make_cfg()
        pushed = []

        def fake_push(c, p):
            pushed.append(p)
            return {"id": "01JCX", "seq": 100 + len(pushed), "updated": False}

        self.quiet_poll(imap, self.conn, cfg, push_fn=fake_push)   # 首次运行：只记录 UID=10
        self.assertEqual(pushed, [])

        imap.messages[11] = make_raw("新的验证码", "GitHub <noreply@github.com>",
                                     "您的验证码是 482913，10 分钟内有效。", message_id="<new-11@github.com>")
        imap.messages[12] = make_raw("广告", "News <news@example.com>", "本周特惠，全场 5 折。", message_id="<ad-12@x>")
        count, out = self.quiet_poll(imap, self.conn, cfg, push_fn=fake_push)
        self.assertEqual(count, 1)
        self.assertEqual(len(pushed), 1)
        self.assertEqual(pushed[0]["code"], "482913")
        self.assertEqual(pushed[0]["priority"], "high")
        self.assertEqual(pushed[0]["dedup_key"], "mail:new-11@github.com")
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "12")
        # message_id 记录的是「最后处理过的邮件」——UID 12 的广告虽未推送，但也已处理并推进游标
        self.assertEqual(mail_watch.get_state(self.conn, "message_id"), "ad-12@x")
        self.assertIn("seq=101", out)
        # 只取了新邮件（11、12），没有重新取 10
        self.assertEqual(imap.fetched, [11, 12])

    def test_third_poll_does_not_reprocess(self):
        imap = FakeIMAP({1: make_raw("验证码", body="验证码是 654321", message_id="<a@x>")})
        cfg = self.make_cfg()
        pushed = []
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 1})
        imap.messages[2] = make_raw("验证码2", body="验证码是 777888", message_id="<b@x>")
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 2})
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 3})
        self.assertEqual(len(pushed), 1)
        self.assertEqual(pushed[0]["code"], "777888")
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "2")

    def test_push_no_code_flag(self):
        imap = FakeIMAP({5: make_raw("月度账单", "Bill <bill@example.com>", "本期账单 88.00 元。", message_id="<bill-5@x>")})
        pushed = []
        cfg_off = self.make_cfg({"PUSH_NO_CODE": "0"})
        self.quiet_poll(imap, self.conn, cfg_off, push_fn=lambda c, p: pushed.append(p) or {"seq": 1})
        imap.messages[6] = make_raw("新功能", "News <news@example.com>", "上线了导出功能。", message_id="<news-6@x>")
        self.quiet_poll(imap, self.conn, cfg_off, push_fn=lambda c, p: pushed.append(p) or {"seq": 2})
        self.assertEqual(pushed, [])
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "6")

        cfg_on = self.make_cfg({"PUSH_NO_CODE": "1"})
        imap.messages[7] = make_raw("新功能2", "News <news@example.com>", "又上线了一个功能。", message_id="<news-7@x>")
        count, out = self.quiet_poll(imap, self.conn, cfg_on, push_fn=lambda c, p: pushed.append(p) or {"seq": 3})
        self.assertEqual(count, 1)
        self.assertEqual(pushed[0]["priority"], "default")
        self.assertEqual(pushed[0]["title"], "📧 新邮件 · News")
        self.assertNotIn("code", pushed[0])

    def test_push_failure_keeps_cursor_and_raises(self):
        imap = FakeIMAP({3: make_raw("验证码", body="验证码是 333333", message_id="<c@x>")})
        cfg = self.make_cfg()
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: {"seq": 1})

        imap.messages[4] = make_raw("验证码2", body="验证码是 444444", message_id="<d@x>")
        imap.messages[5] = make_raw("验证码3", body="验证码是 555555", message_id="<e@x>")

        def failing_push(c, p):
            raise NotifyError("推送失败 HTTP 401 (unauthorized)：invalid token", status=401, code="unauthorized")

        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(NotifyError):
            poll_once(imap, self.conn, cfg, push_fn=failing_push)
        # 游标没有越过失败的那封，下轮会重试
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "3")
        self.assertIn("推送失败", buf.getvalue())

        pushed = []
        count, out = self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 9})
        self.assertEqual(count, 2)
        self.assertEqual([p["code"] for p in pushed], ["444444", "555555"])
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "5")

    def test_duplicate_message_id_skipped(self):
        imap = FakeIMAP({1: make_raw("旧邮件", body="x", message_id="<old@x>")})
        cfg = self.make_cfg()
        pushed = []

        def fake_push(c, p):
            pushed.append(p)
            return {"seq": len(pushed)}

        self.quiet_poll(imap, self.conn, cfg, push_fn=fake_push)   # 首次运行：记录 last_uid=1
        imap.messages[2] = make_raw("验证码", body="验证码是 111111", message_id="<same@x>")
        self.assertEqual(self.quiet_poll(imap, self.conn, cfg, push_fn=fake_push)[0], 1)
        self.assertEqual(mail_watch.get_state(self.conn, "message_id"), "same@x")

        # 同一 Message-ID 再出现（例如邮件被重复投递）→ 跳过，不重复推送
        imap.messages[3] = make_raw("验证码-重发", body="验证码是 111111", message_id="<same@x>")
        count, out = self.quiet_poll(imap, self.conn, cfg, push_fn=fake_push)
        self.assertEqual(count, 0)
        self.assertEqual(len(pushed), 1)
        self.assertIn("跳过重复推送", out)
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "3")

    def test_dry_run_prints_payload_and_does_not_touch_state(self):
        imap = FakeIMAP({1: make_raw("旧", body="x", message_id="<o@x>")})
        cfg = self.make_cfg()
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: {"seq": 1})
        imap.messages[2] = make_raw("新的验证码", "GitHub <noreply@github.com>",
                                    "您的验证码是 482913，10 分钟内有效。", message_id="<dry-2@x>")
        buf = io.StringIO()
        with redirect_stdout(buf):
            count = poll_once(imap, self.conn, cfg, dry_run=True, push_fn=lambda c, p: self.fail("dry-run 不应推送"))
        out = buf.getvalue()
        self.assertEqual(count, 1)
        self.assertIn("dry-run", out)
        payload_json = out.split("—— dry-run：将推送 UID 2 ——", 1)[1].strip()
        printed = json.loads(payload_json)
        self.assertEqual(printed["code"], "482913")
        self.assertEqual(printed["title"], "📧 邮箱验证码 · GitHub")
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "1")  # dry-run 不推进（第一轮记录的是 1）

    def test_first_run_dry_run_records_nothing(self):
        imap = FakeIMAP({10: make_raw("旧", body="x")})
        cfg = self.make_cfg()
        count, out = self.quiet_poll(imap, self.conn, cfg, dry_run=True, push_fn=lambda c, p: self.fail("不应推送"))
        self.assertEqual(count, 0)
        self.assertIsNone(mail_watch.get_state(self.conn, "last_uid"))
        self.assertIn("最新 UID=10", out)

    def test_search_unseen_union_and_disabled(self):
        imap = FakeIMAP({1: make_raw("旧", body="x", message_id="<o@x>")}, unseen={1})
        cfg_on = self.make_cfg({"SEARCH_UNSEEN": "1"})
        self.quiet_poll(imap, self.conn, cfg_on, push_fn=lambda c, p: {"seq": 1})   # 首次运行：只记录 UID=1

        imap.messages[2] = make_raw("验证码", body="验证码是 246810", message_id="<u-2@x>")
        imap.search_calls[:] = []
        pushed = []
        count, out = self.quiet_poll(imap, self.conn, cfg_on, push_fn=lambda c, p: pushed.append(p) or {"seq": 2})
        self.assertEqual(count, 1)
        self.assertEqual(pushed[0]["code"], "246810")
        self.assertIn("UID 2:*", imap.search_calls)
        self.assertIn("UNSEEN", imap.search_calls)

        # 用户已在手机上读过（不再是 Unseen），但 UID 区间仍应覆盖到它
        imap.messages[3] = make_raw("验证码2", body="验证码是 135791", message_id="<u-3@x>")
        imap.unseen = set()
        count, out = self.quiet_poll(imap, self.conn, cfg_on, push_fn=lambda c, p: pushed.append(p) or {"seq": 3})
        self.assertEqual(count, 1)
        self.assertEqual(pushed[1]["code"], "135791")

        # SEARCH_UNSEEN=0：只发 UID 区间查询，不发 UNSEEN 查询
        imap.messages[4] = make_raw("验证码3", body="验证码是 864209", message_id="<u-4@x>")
        imap.search_calls[:] = []
        cfg_off = self.make_cfg({"SEARCH_UNSEEN": "0"})
        count, out = self.quiet_poll(imap, self.conn, cfg_off, push_fn=lambda c, p: pushed.append(p) or {"seq": 4})
        self.assertEqual(count, 1)
        self.assertEqual(imap.search_calls, ["UID 4:*"])

    def test_gbk_mailpushed(self):
        imap = FakeIMAP({1: make_raw("旧", body="x")})
        cfg = self.make_cfg()
        pushed = []
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 1})
        imap.messages[2] = make_gbk_raw("银行登录验证码", "尊敬的客户，您的验证码是 135790，5 分钟内有效。")
        count, out = self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: pushed.append(p) or {"seq": 2})
        self.assertEqual(count, 1)
        self.assertEqual(pushed[0]["code"], "135790")
        self.assertIn("某某银行", pushed[0]["title"])

    def test_fetch_failure_skips_uid(self):
        imap = FakeIMAP({1: make_raw("旧", body="x")})
        cfg = self.make_cfg()
        self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: {"seq": 1})
        # 让 search 返回 2，但 fetch 取不到（模拟邮件刚被删除）
        orig = imap.messages
        imap.messages = dict(orig)
        imap.messages[2] = make_raw("会被删", body="验证码 111111", message_id="<del@x>")

        real_uid = imap.uid

        def uid(command, *args):
            if str(command).lower() == "fetch" and str(args[0]) == "2":
                return "NO", [None]
            return real_uid(command, *args)

        imap.uid = uid
        count, out = self.quiet_poll(imap, self.conn, cfg, push_fn=lambda c, p: self.fail("不应推送"))
        self.assertEqual(count, 0)
        self.assertIn("取信失败", out)
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "2")


# ====================================================================== Config / CLI
class ConfigAndCliTests(BaseConnectorTestCase):

    def test_config_defaults(self):
        cfg = Config(env={})
        self.assertEqual(cfg.imap_port, 993)
        self.assertEqual(cfg.mailbox, "INBOX")
        self.assertEqual(cfg.poll_seconds, 15)
        self.assertEqual(cfg.state_path, "./mail_watch_state.db")
        self.assertFalse(cfg.push_no_code)
        self.assertTrue(cfg.search_unseen)
        self.assertEqual(cfg.missing_required(True),
                         ["IMAP_HOST", "IMAP_USER", "IMAP_PASS", "UNOTIFY_URL", "UNOTIFY_TOKEN"])
        self.assertEqual(cfg.missing_required(False), ["IMAP_HOST", "IMAP_USER", "IMAP_PASS"])

    def test_config_overrides(self):
        cfg = self.make_cfg({"IMAP_PORT": "143", "IMAP_MAILBOX": "INBOX.Codes", "POLL_SECONDS": "5",
                             "STATE_PATH": "/tmp/x.db", "PUSH_NO_CODE": "true", "SEARCH_UNSEEN": "0"})
        self.assertEqual(cfg.imap_port, 143)
        self.assertEqual(cfg.mailbox, "INBOX.Codes")
        self.assertEqual(cfg.poll_seconds, 5.0)
        self.assertEqual(cfg.state_path, "/tmp/x.db")
        self.assertTrue(cfg.push_no_code)
        self.assertFalse(cfg.search_unseen)
        self.assertEqual(cfg.unotify_url, "https://notice.example.com")   # 去掉末尾斜杠
        self.assertEqual(cfg.missing_required(True), [])
        self.assertEqual(cfg.search_unseen, False)

    def test_cli_missing_config_is_readable_not_traceback(self):
        env_backup = dict(os.environ)
        try:
            for key in ("IMAP_HOST", "IMAP_USER", "IMAP_PASS", "UNOTIFY_URL", "UNOTIFY_TOKEN",
                        "IMAP_PORT", "POLL_SECONDS", "STATE_PATH", "PUSH_NO_CODE", "SEARCH_UNSEEN"):
                os.environ.pop(key, None)
            err = io.StringIO()
            from contextlib import redirect_stderr
            with redirect_stderr(err):
                code = mail_watch.main(["--once", "--dry-run"])
            text = err.getvalue()
            self.assertEqual(code, 2)
            self.assertIn("配置缺失", text)
            self.assertIn("IMAP_HOST", text)
            self.assertIn("授权码", text)
            self.assertNotIn("Traceback", text)
        finally:
            os.environ.clear()
            os.environ.update(env_backup)

    def test_cli_help(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                mail_watch.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        help_text = buf.getvalue()
        for word in ("--once", "--dry-run", "--verbose", "IMAP_HOST", "授权码", "只读"):
            self.assertIn(word, help_text)

    def test_state_roundtrip(self):
        self.assertIsNone(mail_watch.get_state(self.conn, "last_uid"))
        mail_watch.set_state(self.conn, "last_uid", 42)
        mail_watch.set_state(self.conn, "last_uid", "43")
        self.assertEqual(mail_watch.get_state(self.conn, "last_uid"), "43")
        # state 表结构：state(key TEXT PRIMARY KEY, value TEXT)
        probe = sqlite3.connect(self.state_path)
        try:
            cols = [row[1] for row in probe.execute("PRAGMA table_info(state)").fetchall()]
        finally:
            probe.close()
        self.assertEqual(cols, ["key", "value"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
