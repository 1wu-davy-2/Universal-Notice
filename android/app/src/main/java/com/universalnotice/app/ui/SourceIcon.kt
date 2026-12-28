package com.universalnotice.app.ui

import android.graphics.Color as AndroidColor
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.universalnotice.app.notify.NotificationHelper

/**
 * 来源标识（v1.3）：
 * - 有 `iconSvg`（非空）时用禁 JS / 禁网络 / 禁文件访问的 WebView 渲染内联 SVG，
 *   放在固定尺寸的圆角容器里，加载失败回退 emoji；
 * - 无 `iconSvg` 时原样展示 emoji 文本（旧渲染不回归）。
 *
 * 通知标题仍走 emoji（见 NotificationHelper），不使用本组件。
 */
@Composable
fun SourceIcon(
    icon: String?,
    iconSvg: String?,
    color: String?,
    modifier: Modifier = Modifier,
    size: Dp = 36.dp
) {
    val svg = iconSvg?.trim().orEmpty()
    val fallbackEmoji = icon?.ifBlank { "📣" } ?: "📣"

    if (svg.isEmpty()) {
        Text(text = fallbackEmoji, modifier = modifier)
        return
    }

    val accent = Color(NotificationHelper.parseColorSafe(color))
    var failed by remember(svg) { mutableStateOf(false) }

    Box(
        modifier = modifier
            .size(size)
            .clip(RoundedCornerShape(10.dp))
            .background(accent.copy(alpha = 0.14f)),
        contentAlignment = Alignment.Center
    ) {
        if (failed) {
            Text(text = fallbackEmoji)
        } else {
            val html = remember(svg) { wrapSvgInHtml(svg) }
            AndroidView(
                modifier = Modifier.size(size * 0.72f),
                factory = { ctx ->
                    WebView(ctx).apply {
                        settings.javaScriptEnabled = false
                        settings.domStorageEnabled = false
                        settings.allowFileAccess = false
                        settings.allowContentAccess = false
                        settings.blockNetworkLoads = true
                        settings.blockNetworkImage = true
                        setBackgroundColor(AndroidColor.TRANSPARENT)
                        webViewClient = object : WebViewClient() {
                            override fun onReceivedError(
                                view: WebView?,
                                errorCode: Int,
                                description: String?,
                                failingUrl: String?
                            ) {
                                failed = true
                            }
                        }
                    }
                },
                update = { web ->
                    web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
                }
            )
        }
    }
}

/** 把服务端校验过的 SVG 包进透明背景、无外边距的 HTML 页面。 */
private fun wrapSvgInHtml(svg: String): String =
    "<!DOCTYPE html><html><head><meta charset=\"utf-8\">" +
        "<style>body{margin:0;background:transparent;display:flex;align-items:center;justify-content:center}" +
        "svg{width:100%;height:100%;display:block}</style></head><body>$svg</body></html>"
