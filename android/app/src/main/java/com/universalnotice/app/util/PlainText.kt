package com.universalnotice.app.util

/**
 * 纯 Kotlin 文本工具（可 JVM 单测，不依赖 Android 框架类）。
 * - markdownToPlain：Markdown → 纯文本摘要（去语法标记）
 * - htmlToPlain：HTML → 纯文本摘要（去 script/style/标签 + 常见实体解码）
 * - notifySummary：通知正文摘要（≤1500 字）
 */
object PlainText {

    private val FENCED_CODE = Regex("```[^\\n]*\\n?([\\s\\S]*?)```")
    private val IMAGE = Regex("!\\[([^\\]]*)\\]\\([^)]*\\)")
    private val LINK = Regex("\\[([^\\]]*)\\]\\([^)]*\\)")
    private val INLINE_CODE = Regex("`([^`]*)`")
    private val BOLD_STAR = Regex("\\*\\*([^*\\n]+)\\*\\*")
    private val BOLD_UNDER = Regex("__([^_\\n]+)__")
    private val STRIKE = Regex("~~([^~\\n]+)~~")
    private val ITALIC_STAR = Regex("\\*([^*\\n]+)\\*")
    private val ITALIC_UNDER = Regex("(?<![A-Za-z0-9])_([^_\\n]+)_(?![A-Za-z0-9])")

    private val HTML_TAG = Regex("<[^>]+>")
    private val HEADING = Regex("^#{1,6}\\s+")
    private val QUOTE = Regex("^>\\s?")
    private val UL_MARKER = Regex("^[-*+]\\s+")
    private val OL_MARKER = Regex("^\\d+[.)]\\s+")
    private val HR_LINE = Regex("^(?:[-*_]\\s*){3,}$")
    private val TABLE_LIKE = Regex("^\\|?[\\s:|-]+\\|?$")

    private val SCRIPT_STYLE = Regex("(?is)<(script|style)[^>]*>.*?</\\1>")
    private val COMMENT = Regex("(?s)<!--.*?-->")
    private val BR_TAG = Regex("(?i)<br\\s*/?>")
    private val BLOCK_END = Regex("(?i)</(p|div|li|h[1-6]|tr|blockquote|pre|table|ul|ol)>")
    private val LI_START = Regex("(?i)<li[^>]*>")
    private val CELL_END = Regex("(?i)</t[dh]>")

    private val NUM_ENTITY = Regex("&#(\\d{1,7});")
    private val HEX_ENTITY = Regex("&#[xX]([0-9a-fA-F]{1,6});")

    private val MULTI_SPACE = Regex("[ \\t\\u00A0]{2,}")
    private val MULTI_BLANK = Regex("\\n{3,}")
    private val NEWLINE_PAD = Regex(" *\\n *")
    private val ANY_SPACE = Regex("\\s+")

    // ------------------------------------------------------------------ 截断/摘要

    /** 截断到 max 长度以内（超长时末尾补 "…"，结果长度 ≤ max）。 */
    fun truncate(text: String, max: Int): String {
        if (max <= 0) return ""
        if (text.length <= max) return text
        return text.take(max - 1).trimEnd() + "…"
    }

    /** 单行预览：压缩空白后截断。 */
    fun preview(text: String, max: Int = 120): String =
        truncate(ANY_SPACE.replace(text, " ").trim(), max)

    /** 已知 format 枚举（v1.1：text | markdown | html | code | image | auto）。 */
    private val KNOWN_FORMATS = setOf("text", "markdown", "html", "code", "image", "auto")

    /** 规范化 format：小写；未知/空值回退 text（服务端 auto 已解析为具体格式，App 收到未知值一律按 text）。 */
    fun normalizeFormat(format: String?): String {
        val f = format?.trim()?.lowercase() ?: return "text"
        return if (f in KNOWN_FORMATS) f else "text"
    }

    /** 按 format 把正文转成纯文本（未截断）。 */
    fun summary(body: String, format: String): String = when (normalizeFormat(format)) {
        "markdown" -> markdownToPlain(body)
        "html" -> htmlToPlain(body)
        else -> body.trim()
    }

    /** 通知 BigText 正文：正文转纯文本并截断到 1500 字。 */
    fun notifySummary(body: String, format: String): String = truncate(summary(body, format), 1500)

    /** 图片消息摘要前缀。 */
    const val IMAGE_PREFIX = "[图片]"

    /**
     * 消息一行摘要（通知 BigText / 列表预览共用）：
     * - image → `[图片] <title>`（正文是图片 URL，不作为摘要文本）；
     * - 其余 → 正文纯文本压缩空白后截断到 max。
     */
    fun messageSummary(body: String, title: String, format: String, max: Int = 120): String {
        if (normalizeFormat(format) == "image") {
            val t = title.trim()
            return if (t.isEmpty()) IMAGE_PREFIX else "$IMAGE_PREFIX $t"
        }
        return preview(summary(body, format), max)
    }

    // ------------------------------------------------------------------ Markdown → 纯文本

    fun markdownToPlain(input: String): String {
        if (input.isEmpty()) return ""
        var s = input.replace("\r\n", "\n").replace('\r', '\n')

        // 围栏代码块：保留代码内容
        s = FENCED_CODE.replace(s) { it.groupValues[1] }
        s = s.replace("```", "")

        // 图片 / 链接：保留文字
        s = IMAGE.replace(s) { it.groupValues[1] }
        s = LINK.replace(s) { it.groupValues[1] }

        // 行内代码
        s = INLINE_CODE.replace(s) { it.groupValues[1] }

        // 强调 / 删除线
        s = BOLD_STAR.replace(s) { it.groupValues[1] }
        s = BOLD_UNDER.replace(s) { it.groupValues[1] }
        s = STRIKE.replace(s) { it.groupValues[1] }
        s = ITALIC_STAR.replace(s) { it.groupValues[1] }
        s = ITALIC_UNDER.replace(s) { it.groupValues[1] }

        // 内嵌 HTML 标签
        s = HTML_TAG.replace(s, "")

        val sb = StringBuilder()
        for (rawLine in s.split("\n")) {
            var line = rawLine.trim()
            if (line.isEmpty()) {
                sb.append('\n')
                continue
            }
            if (HR_LINE.matches(line)) continue
            if (line.contains('-') && TABLE_LIKE.matches(line)) continue
            // 引用前缀（允许嵌套）
            var guard = 0
            while (QUOTE.containsMatchIn(line) && guard < 8) {
                line = QUOTE.replaceFirst(line, "")
                guard++
            }
            line = HEADING.replaceFirst(line, "")
            line = UL_MARKER.replaceFirst(line, "")
            line = OL_MARKER.replaceFirst(line, "")
            // 表格竖线 → 空格
            line = line.replace("|", " ")
            line = MULTI_SPACE.replace(line, " ")
            line = line.trim()
            if (line.isNotEmpty()) {
                sb.append(line).append('\n')
            }
        }
        var out = sb.toString()
        out = MULTI_BLANK.replace(out, "\n\n")
        return out.trim()
    }

    // ------------------------------------------------------------------ HTML → 纯文本

    fun htmlToPlain(input: String): String {
        if (input.isEmpty()) return ""
        var s = input.replace("\r\n", "\n").replace('\r', '\n')
        s = SCRIPT_STYLE.replace(s, "")
        s = COMMENT.replace(s, "")
        s = BR_TAG.replace(s, "\n")
        s = LI_START.replace(s, "\n• ")
        s = CELL_END.replace(s, " ")
        s = BLOCK_END.replace(s, "\n")
        s = HTML_TAG.replace(s, "")
        s = decodeEntities(s)
        s = MULTI_SPACE.replace(s, " ")
        s = NEWLINE_PAD.replace(s, "\n")
        s = MULTI_BLANK.replace(s, "\n\n")
        return s.trim()
    }

    private fun decodeEntities(input: String): String {
        var s = input
        s = HEX_ENTITY.replace(s) { m ->
            val code = m.groupValues[1].toIntOrNull(16)
            if (code != null && Character.isValidCodePoint(code)) String(Character.toChars(code)) else m.value
        }
        s = NUM_ENTITY.replace(s) { m ->
            val code = m.groupValues[1].toIntOrNull()
            if (code != null && Character.isValidCodePoint(code)) String(Character.toChars(code)) else m.value
        }
        s = s.replace("&nbsp;", " ")
        s = s.replace("&quot;", "\"")
        s = s.replace("&apos;", "'")
        s = s.replace("&lt;", "<")
        s = s.replace("&gt;", ">")
        s = s.replace("&amp;", "&")
        return s
    }
}
