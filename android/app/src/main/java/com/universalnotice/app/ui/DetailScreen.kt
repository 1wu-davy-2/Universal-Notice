package com.universalnotice.app.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color as AndroidColor
import android.net.Uri
import android.text.method.LinkMovementMethod
import android.view.View
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.TextView
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.universalnotice.app.notify.NotificationHelper
import com.universalnotice.app.util.ImageHtml
import com.universalnotice.app.util.PlainText
import com.universalnotice.app.util.formatIsoLocal
import com.universalnotice.app.util.isHttpUrl
import io.noties.markwon.AbstractMarkwonPlugin
import io.noties.markwon.LinkResolver
import io.noties.markwon.Markwon
import io.noties.markwon.MarkwonConfiguration
import io.noties.markwon.ext.tables.TablePlugin
import io.noties.markwon.linkify.LinkifyPlugin

/**
 * 消息详情：标题 / 来源 / 时间 / 标签；actions 按钮行（copy → 直接写剪贴板 + Toast；open → 浏览器）；
 * 正文按 format 渲染：text（SelectionContainer）/ markdown（Markwon）/ html（WebView 禁 JS）/ code（等宽 + 复制）。
 * 进入即标已读（LaunchedEffect → vm.markRead）。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DetailScreen(vm: AppViewModel, messageId: String, onBack: () -> Unit) {
    val all by vm.allMessages.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val message = all.firstOrNull { it.id == messageId }

    LaunchedEffect(messageId) {
        vm.markRead(messageId)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("通知详情") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(imageVector = Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                    }
                }
            )
        }
    ) { padding ->
        val msg = message
        if (msg == null) {
            Box(
                modifier = Modifier
                    .padding(padding)
                    .fillMaxSize(),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = "消息不存在或已删除",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            return@Scaffold
        }

        val source = msg.source
        val accent = parseColorSafe(source?.color)
        val actions = remember(msg.id, msg.actions, msg.code, msg.title, msg.body, msg.format) {
            NotificationHelper.resolveActions(msg)
        }

        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            // ---------------- 来源 / 优先级 / 时间
            Row(verticalAlignment = Alignment.CenterVertically) {
                SourceIcon(
                    icon = source?.icon,
                    iconSvg = source?.iconSvg,
                    color = source?.color,
                    size = 36.dp
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = source?.name ?: "通知",
                    style = MaterialTheme.typography.labelLarge,
                    color = accent,
                    fontWeight = FontWeight.SemiBold
                )
                Spacer(Modifier.width(8.dp))
                Surface(
                    shape = RoundedCornerShape(50),
                    color = accent.copy(alpha = 0.14f)
                ) {
                    Text(
                        text = priorityLabel(msg.priority),
                        style = MaterialTheme.typography.labelSmall,
                        color = accent,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                    )
                }
            }
            Spacer(Modifier.height(8.dp))

            // ---------------- 标题
            Text(
                text = msg.title.ifBlank { "（无标题）" },
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.SemiBold
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = formatIsoLocal(msg.createdAt, "yyyy-MM-dd HH:mm:ss") +
                    if (msg.updatedAt.isNotBlank() && msg.updatedAt != msg.createdAt) {
                        " · 更新于 " + formatIsoLocal(msg.updatedAt, "MM-dd HH:mm")
                    } else {
                        ""
                    },
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            // ---------------- 标签
            if (msg.tags.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    msg.tags.forEach { tag ->
                        Surface(
                            shape = RoundedCornerShape(50),
                            color = MaterialTheme.colorScheme.surfaceVariant
                        ) {
                            Text(
                                text = "#$tag",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                            )
                        }
                    }
                }
            }

            // ---------------- 验证码（可选）
            val code = msg.code
            if (!code.isNullOrBlank()) {
                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(MaterialTheme.colorScheme.primaryContainer)
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "验证码 / 密钥",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer
                        )
                        Text(
                            text = code,
                            style = MaterialTheme.typography.titleLarge,
                            fontFamily = FontFamily.Monospace,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onPrimaryContainer
                        )
                    }
                    TextButton(onClick = { copyToClipboard(context, "验证码", code) }) {
                        Text("复制")
                    }
                }
            }

            // ---------------- actions 按钮行
            if (actions.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    actions.forEach { action ->
                        if (action.type == "open") {
                            OutlinedButton(onClick = { openUrl(context, action.value) }) {
                                Text(action.label.ifBlank { "打开" })
                            }
                        } else {
                            Button(onClick = { copyToClipboard(context, action.label, action.value) }) {
                                Text(action.label.ifBlank { "复制" })
                            }
                        }
                    }
                }
            }
            val clickUrl = msg.clickUrl
            if (isHttpUrl(clickUrl)) {
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = { openUrl(context, clickUrl.orEmpty()) }) {
                    Text("打开链接")
                }
            }

            Spacer(Modifier.height(16.dp))

            // ---------------- 正文
            when (PlainText.normalizeFormat(msg.format)) {
                "markdown" -> MarkdownContent(markdown = msg.body)
                "html" -> HtmlContent(html = msg.body)
                "code" -> CodeContent(code = msg.body) { text -> copyToClipboard(context, "内容", text) }
                "image" -> ImageContent(url = msg.body)
                else -> SelectionContainer {
                    Text(
                        text = msg.body,
                        style = MaterialTheme.typography.bodyLarge,
                        lineHeight = 24.sp
                    )
                }
            }

            Spacer(Modifier.height(32.dp))
        }
    }
}

private fun priorityLabel(priority: Int): String = when {
    priority <= 1 -> "最低"
    priority == 2 -> "低"
    priority == 3 -> "普通"
    priority == 4 -> "高"
    else -> "紧急"
}

/** 前台写剪贴板（Activity context 可用）+ Toast。 */
private fun copyToClipboard(context: Context, label: String, value: String) {
    try {
        val cm = context.getSystemService(ClipboardManager::class.java)
        if (cm == null) {
            Toast.makeText(context, "复制失败", Toast.LENGTH_SHORT).show()
            return
        }
        cm.setPrimaryClip(ClipData.newPlainText(label.ifEmpty { "内容" }, value))
        Toast.makeText(context, "已复制：$value", Toast.LENGTH_SHORT).show()
    } catch (e: Exception) {
        Toast.makeText(context, "复制失败", Toast.LENGTH_SHORT).show()
    }
}

/** 只允许 http/https 链接；浏览器打开失败时 Toast。 */
private fun openUrl(context: Context, url: String) {
    if (!isHttpUrl(url)) {
        Toast.makeText(context, "不支持的链接", Toast.LENGTH_SHORT).show()
        return
    }
    try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url.trim())))
    } catch (e: Exception) {
        Toast.makeText(context, "无法打开链接", Toast.LENGTH_SHORT).show()
    }
}

// ------------------------------------------------------------------ Markdown（Markwon）

@Composable
private fun MarkdownContent(markdown: String) {
    val context = LocalContext.current
    val markwon = remember(context) {
        // 自定义链接解析：仅 http/https → 系统浏览器（Markwon 4.6.2 通过 MarkwonConfiguration.Builder 配置）
        val linkPlugin = object : AbstractMarkwonPlugin() {
            override fun configureConfiguration(builder: MarkwonConfiguration.Builder) {
                builder.linkResolver(object : LinkResolver {
                    override fun resolve(view: View, link: String) {
                        openUrl(view.context, link)
                    }
                })
            }
        }
        Markwon.builder(context)
            .usePlugin(TablePlugin.create(context))
            .usePlugin(LinkifyPlugin.create())
            .usePlugin(linkPlugin)
            .build()
    }
    val textColor = MaterialTheme.colorScheme.onSurface.toArgb()
    val linkColor = MaterialTheme.colorScheme.primary.toArgb()

    AndroidView(
        modifier = Modifier.fillMaxWidth(),
        factory = { ctx ->
            TextView(ctx).apply {
                textSize = 15f
                setTextIsSelectable(true)
                movementMethod = LinkMovementMethod.getInstance()
            }
        },
        update = { tv ->
            tv.setTextColor(textColor)
            tv.setLinkTextColor(linkColor)
            markwon.setMarkdown(tv, markdown)
        }
    )
}

// ------------------------------------------------------------------ HTML（WebView，严格禁用脚本/文件/网络）

@Composable
private fun HtmlContent(html: String) {
    val dark = androidx.compose.foundation.isSystemInDarkTheme()
    val wrapped = remember(html, dark) { wrapHtml(html, dark) }

    AndroidView(
        modifier = Modifier
            .fillMaxWidth()
            .height(420.dp)
            .clip(RoundedCornerShape(10.dp)),
        factory = { ctx ->
            WebView(ctx).apply {
                settings.javaScriptEnabled = false
                settings.domStorageEnabled = false
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.blockNetworkImage = true
                settings.blockNetworkLoads = true
                settings.loadWithOverviewMode = true
                settings.useWideViewPort = true
                setBackgroundColor(AndroidColor.TRANSPARENT)
                webViewClient = WebViewClient()
            }
        },
        update = { web ->
            web.loadDataWithBaseURL(null, wrapped, "text/html", "utf-8", null)
        }
    )
}

private fun wrapHtml(body: String, dark: Boolean): String {
    val css = "body{margin:12px;font:15px/1.6 -apple-system,sans-serif;color:#1f2328;word-break:break-word;background:#ffffff}" +
        "pre{background:#f6f8fa;padding:10px;overflow:auto;border-radius:8px}" +
        "code{font-family:monospace}" +
        "table{border-collapse:collapse}" +
        "td,th{border:1px solid #d0d7de;padding:4px 8px}" +
        "blockquote{border-left:3px solid #d0d7de;margin:0;padding-left:10px;color:#57606a}" +
        "@media(prefers-color-scheme:dark){body{color:#e6edf3} pre{background:#161b22} td,th{border-color:#30363d}}" +
        (if (dark) "body{color:#e6edf3;background:#0f1419} pre{background:#161b22} td,th{border-color:#30363d} blockquote{color:#9ba7b4}" else "")
    return "<!DOCTYPE html><html><head><meta charset=\"utf-8\">" +
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">" +
        "<style>$css</style></head><body>$body</body></html>"
}

// ------------------------------------------------------------------ image 格式（WebView，仅本条允许网络图片）

@Composable
private fun ImageContent(url: String) {
    val dark = androidx.compose.foundation.isSystemInDarkTheme()
    if (!isHttpUrl(url)) {
        // 非 http/https URL：退回纯文本展示，避免 WebView 加载空内容
        SelectionContainer {
            Text(
                text = url,
                style = MaterialTheme.typography.bodyLarge,
                lineHeight = 24.sp
            )
        }
        return
    }
    val html = remember(url, dark) { ImageHtml.buildImageHtml(url, dark) }

    AndroidView(
        modifier = Modifier
            .fillMaxWidth()
            .height(360.dp)
            .clip(RoundedCornerShape(10.dp)),
        factory = { ctx ->
            WebView(ctx).apply {
                // 与 html 格式一致：禁用脚本 / DOM Storage / 文件访问；
                // 仅 image 格式放开网络图片与网络加载（blockNetworkImage/Loads = false）。
                settings.javaScriptEnabled = false
                settings.domStorageEnabled = false
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.blockNetworkImage = false
                settings.blockNetworkLoads = false
                settings.loadWithOverviewMode = true
                settings.useWideViewPort = true
                setBackgroundColor(AndroidColor.TRANSPARENT)
                webViewClient = WebViewClient()
            }
        },
        update = { web ->
            web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
        }
    )
}

// ------------------------------------------------------------------ code 格式

@Composable
private fun CodeContent(code: String, onCopy: (String) -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .padding(12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "代码 / 密钥",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.weight(1f)
            )
            TextButton(onClick = { onCopy(code) }) {
                Text("复制")
            }
        }
        Spacer(Modifier.height(4.dp))
        SelectionContainer {
            Text(
                text = code,
                fontFamily = FontFamily.Monospace,
                fontSize = 14.sp,
                lineHeight = 20.sp
            )
        }
    }
}
