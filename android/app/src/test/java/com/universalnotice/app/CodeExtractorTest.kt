package com.universalnotice.app

import com.universalnotice.app.notify.CodeExtractor
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CodeExtractorTest {

    @Test
    fun extractsChineseCodes() {
        assertEquals("123456", CodeExtractor.extract("验证码：123456"))
        assertEquals("482913", CodeExtractor.extract("您的校验码是 482913，10 分钟内有效"))
        assertEquals("G-482913", CodeExtractor.extract("G-482913"))
    }

    @Test
    fun extractsEnglishCodes() {
        assertEquals("123456", CodeExtractor.extract("Your verification code is 123456"))
        assertEquals("9283", CodeExtractor.extract("OTP: 9283"))
    }

    @Test
    fun ignoresNonCodes() {
        assertNull(CodeExtractor.extract("订单号 20261227 已发货"))
        assertNull(CodeExtractor.extract("价格 99 元"))
    }

    @Test
    fun handlesEmptyInput() {
        assertNull(CodeExtractor.extract(""))
        assertNull(CodeExtractor.extract(null))
    }

    // ------------------------------------------------------------ v1.2 新增

    @Test
    fun extractsMoreChineseKeywords() {
        assertEquals("246810", CodeExtractor.extract("安全码：246810"))
        assertEquals("135790", CodeExtractor.extract("您的登录码是 135790，5 分钟有效"))
        assertEquals("112233", CodeExtractor.extract("激活码 112233"))
        assertEquals("445566", CodeExtractor.extract("提取码：445566"))
        assertEquals("778899", CodeExtractor.extract("邀请码 778899 仅限今日"))
        assertEquals("909090", CodeExtractor.extract("本次口令：909090"))
    }

    @Test
    fun extractsMoreEnglishKeywords() {
        assertEquals("654321", CodeExtractor.extract("Your security code is 654321"))
        assertEquals("111222", CodeExtractor.extract("login code: 111222"))
        assertEquals("333444", CodeExtractor.extract("one-time code 333444"))
        assertEquals("555666", CodeExtractor.extract("one time code: 555666"))
        assertEquals("777888", CodeExtractor.extract("passcode 777888"))
        assertEquals("999000", CodeExtractor.extract("PIN 999000"))
    }

    @Test
    fun extractsPrefixedCodes() {
        assertEquals("ABC-123456", CodeExtractor.extract("工单 ABC-123456 已受理"))
        assertEquals("G-482913", CodeExtractor.extract("G-482913"))
    }

    @Test
    fun extractsSecretKeys() {
        assertEquals("sk-abcdefghij123456", CodeExtractor.extract("key: sk-abcdefghij123456"))
        assertEquals("sk_live_abcdefghij123456", CodeExtractor.extract("sk_live_abcdefghij123456"))
        assertEquals("sk_test_abcdefghij123456", CodeExtractor.extract("sk_test_abcdefghij123456"))
        assertEquals("ghp_abcdefghij123456", CodeExtractor.extract("token ghp_abcdefghij123456"))
        assertEquals("gho_abcdefghij123456", CodeExtractor.extract("gho_abcdefghij123456"))
        assertEquals("github_pat_abcdefghij123456", CodeExtractor.extract("github_pat_abcdefghij123456"))
        assertEquals("AKIAABCDEFGHIJKLMNOP", CodeExtractor.extract("AKIAABCDEFGHIJKLMNOP"))
        assertEquals("xoxb-1234567890abcdef", CodeExtractor.extract("xoxb-1234567890abcdef"))
    }

    @Test
    fun shortSecretLikeStringsAreNotKeys() {
        assertNull(CodeExtractor.extract("sk-abc123"))
        assertNull(CodeExtractor.extract("ghp_12345"))
    }

    @Test
    fun englishKeywordDoesNotMatchInsideWord() {
        assertNull(CodeExtractor.extract("the spinning wheel is red today"))
    }

    @Test
    fun explicitCodeTakesPrecedence() {
        assertEquals("111222", CodeExtractor.extractFor("111222", "标题", "验证码：999888"))
        assertEquals("111222", CodeExtractor.extractFor(" 111222 ", "标题", "正文"))
    }

    @Test
    fun explicitCodeBlankFallsBackToRegex() {
        assertEquals("482913", CodeExtractor.extractFor(null, "登录", "您的校验码是 482913"))
        assertEquals("482913", CodeExtractor.extractFor("", "登录", "您的校验码是 482913"))
        assertEquals("482913", CodeExtractor.extractFor("   ", "登录", "您的校验码是 482913"))
    }

    @Test
    fun extractForTextOverload() {
        assertEquals("123456", CodeExtractor.extractFor(null, "验证码：123456"))
        assertEquals("123456", CodeExtractor.extractFor("123456", "验证码：999888"))
        assertNull(CodeExtractor.extractFor(null, "没有任何编码的正文"))
    }
}
