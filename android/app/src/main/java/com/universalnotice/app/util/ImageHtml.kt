package com.universalnotice.app.util

/**
 * image 格式正文渲染的纯逻辑（可 JVM 单测，不依赖 Android 框架类）。
 * 详情页用 WebView 渲染单个 `<img>`，URL 需先转义再拼进 src 属性。
 */
object ImageHtml {

    /** 转义 HTML 属性文本：`&` → `&amp;`、`"` → `&quot;`、`<` → `&lt;`、`>` → `&gt;`。 */
    fun escapeHtmlAttribute(value: String): String = value
        .replace("&", "&amp;")
        .replace("\"", "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")

    /**
     * 生成包裹 viewport 与深浅色适配的完整 HTML：
     * `<img src="…" style="max-width:100%;height:auto;display:block">`。
     * 调用方保证 url 为 http/https；此处不做协议校验。
     */
    fun buildImageHtml(url: String, dark: Boolean): String {
        val safeUrl = escapeHtmlAttribute(url.trim())
        val pageBg = if (dark) "#0f1419" else "#ffffff"
        val css = "body{margin:12px;background:$pageBg;display:flex;justify-content:center}" +
            "img{max-width:100%;height:auto;display:block;border-radius:8px}"
        return "<!DOCTYPE html><html><head><meta charset=\"utf-8\">" +
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">" +
            "<style>$css</style></head><body>" +
            "<img src=\"$safeUrl\" alt=\"图片\" style=\"max-width:100%;height:auto;display:block\">" +
            "</body></html>"
    }
}
