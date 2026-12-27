package com.universalnotice.app.util

/**
 * 服务器地址与 WebSocket 地址推导（纯 Kotlin，可 JVM 单测）。
 */

/** trim + 去掉尾部所有 '/'；不做协议补全（由 UI 校验 http/https）。 */
fun normalizeServerUrl(raw: String): String {
    var s = raw.trim()
    while (s.endsWith("/")) {
        s = s.dropLast(1)
    }
    return s
}

/** 校验服务器地址是否以 http:// 或 https:// 开头（大小写不敏感）。 */
fun isValidServerUrl(raw: String): Boolean {
    val s = normalizeServerUrl(raw).lowercase()
    return s.startsWith("http://") || s.startsWith("https://")
}

/**
 * serverUrl + sinceSeq → WS 地址：
 * `https://a.com/` + 12 → `wss://a.com/api/v1/ws?since_seq=12`
 * `http://192.168.1.2:8080` + 0 → `ws://192.168.1.2:8080/api/v1/ws?since_seq=0`
 */
fun buildWsUrl(serverUrl: String, sinceSeq: Long): String {
    val base = normalizeServerUrl(serverUrl)
    val wsBase = when {
        base.startsWith("https://", ignoreCase = true) -> "wss://" + base.substring("https://".length)
        base.startsWith("http://", ignoreCase = true) -> "ws://" + base.substring("http://".length)
        base.startsWith("wss://", ignoreCase = true) -> base
        base.startsWith("ws://", ignoreCase = true) -> base
        else -> base
    }
    return "$wsBase/api/v1/ws?since_seq=$sinceSeq"
}

/** ws(s) → http(s)，用于展示或调试。 */
fun wsToHttp(url: String): String = when {
    url.startsWith("wss://", ignoreCase = true) -> "https://" + url.substring("wss://".length)
    url.startsWith("ws://", ignoreCase = true) -> "http://" + url.substring("ws://".length)
    else -> url
}

/** 是否为允许在浏览器/WebView 中打开的 http(s) 链接。 */
fun isHttpUrl(url: String?): Boolean {
    if (url.isNullOrBlank()) return false
    val u = url.trim().lowercase()
    return u.startsWith("http://") || u.startsWith("https://")
}
