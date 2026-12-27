package com.universalnotice.app

import com.universalnotice.app.util.ImageHtml
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.1：image WebView HTML 模板与 URL 转义纯函数测试。 */
class ImageHtmlTest {

    @Test
    fun escapesHtmlAttributeCharacters() {
        val raw = """https://img.example.com/a.png?a=1&b=2&q=<x>"y""""
        val escaped = ImageHtml.escapeHtmlAttribute(raw)
        assertTrue(escaped.contains("&amp;"))
        assertTrue(escaped.contains("&lt;"))
        assertTrue(escaped.contains("&gt;"))
        assertTrue(escaped.contains("&quot;"))
        assertFalseContains(escaped, "&amp;amp;")
    }

    @Test
    fun buildImageHtmlWrapsImgWithViewportAndStyle() {
        val url = "https://img.example.com/a.png?a=1&b=2"
        val html = ImageHtml.buildImageHtml(url, dark = false)
        assertTrue(html.contains("<meta name=\"viewport\""))
        assertTrue(html.contains("max-width:100%"))
        assertTrue(html.contains("height:auto"))
        assertTrue(html.contains("display:block"))
        // URL 中的 & 已转义为 &amp;，未转义的裸 & 不应出现在 src 里
        assertTrue(html.contains("src=\"https://img.example.com/a.png?a=1&amp;b=2\""))
    }

    @Test
    fun buildImageHtmlDarkThemeUsesDarkBackground() {
        val dark = ImageHtml.buildImageHtml("https://img.example.com/a.png", dark = true)
        assertTrue(dark.contains("#0f1419"))
        val light = ImageHtml.buildImageHtml("https://img.example.com/a.png", dark = false)
        assertTrue(light.contains("#ffffff"))
    }

    private fun assertFalseContains(actual: String, forbidden: String) {
        org.junit.Assert.assertFalse("应不包含 $forbidden", actual.contains(forbidden))
    }
}
