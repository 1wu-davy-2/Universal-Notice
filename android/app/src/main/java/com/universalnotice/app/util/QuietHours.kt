package com.universalnotice.app.util

import com.universalnotice.app.data.QuietHoursPatch

/**
 * 免打扰时段设置的纯逻辑（可 JVM 单测，不依赖 Android 框架类）。
 * HH:MM 格式对齐服务端契约：`^([01]\d|2[0-3]):[0-5]\d$`。
 */
object QuietHoursValidator {

    /** HH:MM 正则：00:00 – 23:59。 */
    val HHMM_REGEX = Regex("^([01]\\d|2[0-3]):[0-5]\\d$")

    /** 是否为合法 HH:MM（24 小时制）。 */
    fun isValidHhmm(value: String?): Boolean {
        if (value == null) return false
        return HHMM_REGEX.matches(value.trim())
    }

    /**
     * 客户端保存前校验。
     * @return 中文错误提示；null 表示通过。
     */
    fun validate(start: String, end: String, timezone: String): String? {
        if (timezone.isBlank()) return "请填写时区（IANA 时区名，如 Asia/Shanghai）"
        if (!isValidHhmm(start)) return "开始时间格式不正确，应为 HH:MM（如 23:00）"
        if (!isValidHhmm(end)) return "结束时间格式不正确，应为 HH:MM（如 09:30）"
        return null
    }
}

/** 构造 PATCH 请求的 quiet_hours 子集字段；空白文本按 null（不发送）处理。 */
fun buildQuietHoursPatch(
    enabled: Boolean,
    start: String,
    end: String,
    timezone: String
): QuietHoursPatch = QuietHoursPatch(
    enabled = enabled,
    start = start.trim().ifBlank { null },
    end = end.trim().ifBlank { null },
    timezone = timezone.trim().ifBlank { null }
)
