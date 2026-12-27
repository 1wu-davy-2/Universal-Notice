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
    }
}
