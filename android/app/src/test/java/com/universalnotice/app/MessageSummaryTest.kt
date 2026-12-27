package com.universalnotice.app

import com.universalnotice.app.util.PlainText
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.1：image 摘要 `[图片] <title>`、format 规范化与未知格式回退 text。 */
class MessageSummaryTest {

    @Test
    fun imageSummaryIncludesTitle() {
        val summary = PlainText.messageSummary("https://img.example.com/a.png", "订单提醒", "image")
        assertEquals("[图片] 订单提醒", summary)
    }

    @Test
    fun imageSummaryWithoutTitleFallsBackToPrefix() {
        assertEquals("[图片]", PlainText.messageSummary("https://img.example.com/a.png", "", "image"))
        assertEquals("[图片]", PlainText.messageSummary("https://img.example.com/a.png", "  ", "image"))
    }

    @Test
    fun nonImageUsesBodyPlainText() {
        val summary = PlainText.messageSummary("**正文** 内容", "标题", "markdown")
        assertTrue(summary.contains("正文"))
        assertFalse(summary.contains("**"))
    }

    @Test
    fun normalizeFormatKnownAndUnknown() {
        assertEquals("text", PlainText.normalizeFormat(null))
        assertEquals("text", PlainText.normalizeFormat(""))
        assertEquals("text", PlainText.normalizeFormat("unknown"))
        assertEquals("image", PlainText.normalizeFormat("IMAGE"))
        assertEquals("auto", PlainText.normalizeFormat("auto"))
        assertEquals("markdown", PlainText.normalizeFormat(" Markdown "))
    }

    @Test
    fun summaryUnknownFormatFallsBackToBody() {
        assertEquals("原文", PlainText.summary("原文", "weird-format"))
        assertEquals("原文", PlainText.summary("原文", ""))
    }
}
