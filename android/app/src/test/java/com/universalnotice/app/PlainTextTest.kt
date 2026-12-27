package com.universalnotice.app

import com.universalnotice.app.util.PlainText
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PlainTextTest {

    @Test
    fun markdownToPlainRemovesSyntax() {
        val md = "# 标题\n\n这是 **加粗** 和 `code` 以及 [链接](https://example.com)。\n\n```kotlin\nval a = 1\n```\n\n- 项目一\n- 项目二\n"
        val plain = PlainText.markdownToPlain(md)
        assertTrue(plain.contains("标题"))
        assertFalse(plain.contains("#"))
        assertTrue(plain.contains("加粗"))
        assertFalse(plain.contains("**"))
        assertTrue(plain.contains("val a = 1"))
        assertTrue(plain.contains("项目一"))
        assertFalse(plain.contains("- 项目"))
        assertTrue(plain.contains("链接"))
        assertFalse(plain.contains("https://example.com"))
    }

    @Test
    fun htmlToPlainStripsTagsAndScripts() {
        val plain = PlainText.htmlToPlain("<p>a <b>b</b></p><script>x</script>")
        assertEquals("a b", plain)
        assertFalse(plain.contains("<"))
        assertFalse(plain.contains("script"))
    }

    @Test
    fun decodesEntities() {
        assertEquals("A & B 'c' d", PlainText.htmlToPlain("<p>A &amp; B &#39;c&#39; d</p>"))
        assertEquals("a b", PlainText.htmlToPlain("a&nbsp;b"))
    }

    @Test
    fun truncatesToMaxLength() {
        val longText = "a".repeat(2000)
        val truncated = PlainText.truncate(longText, 100)
        assertTrue(truncated.length <= 100)
        assertTrue(truncated.endsWith("…"))
        assertEquals("abc", PlainText.truncate("abc", 100))
        val summary = PlainText.notifySummary("<p>" + "b".repeat(3000) + "</p>", "html")
        assertTrue(summary.length <= 1500)
    }

    @Test
    fun previewCollapsesWhitespace() {
        assertEquals("hello world", PlainText.preview("  hello \n\n  world  ", 100))
    }
}
