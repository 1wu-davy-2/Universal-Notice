package com.universalnotice.app

import com.universalnotice.app.util.buildWsUrl
import com.universalnotice.app.util.isValidServerUrl
import com.universalnotice.app.util.normalizeServerUrl
import com.universalnotice.app.util.wsToHttp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UrlsTest {

    @Test
    fun buildsWssUrlFromHttps() {
        assertEquals(
            "wss://a.com/api/v1/ws?since_seq=12",
            buildWsUrl("https://a.com/", 12)
        )
    }

    @Test
    fun buildsWsUrlFromHttp() {
        assertEquals(
            "ws://192.168.1.2:8080/api/v1/ws?since_seq=0",
            buildWsUrl("http://192.168.1.2:8080", 0)
        )
    }

    @Test
    fun normalizesServerUrl() {
        assertEquals("a.com", normalizeServerUrl(" a.com "))
        assertEquals("https://a.com", normalizeServerUrl("https://a.com///"))
        assertEquals("", normalizeServerUrl("   "))
    }

    @Test
    fun validatesServerUrlScheme() {
        assertTrue(isValidServerUrl("https://notice.example.com"))
        assertTrue(isValidServerUrl("http://192.168.1.10:8080/"))
        assertFalse(isValidServerUrl("notice.example.com"))
        assertFalse(isValidServerUrl("ftp://a.com"))
    }

    @Test
    fun convertsWsToHttp() {
        assertEquals("https://a.com/x", wsToHttp("wss://a.com/x"))
        assertEquals("http://a.com/x", wsToHttp("ws://a.com/x"))
    }
}
