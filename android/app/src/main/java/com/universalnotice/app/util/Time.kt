package com.universalnotice.app.util

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit

/** 当前 UTC 时间，ISO-8601 带 Z，精确到秒：2026-12-27T14:00:00Z（对齐契约时间格式）。 */
fun nowIso(): String = Instant.now().truncatedTo(ChronoUnit.SECONDS).toString()

/** 解析 ISO-8601 时间为毫秒时间戳；失败返回 null。 */
fun parseIsoMillis(iso: String?): Long? {
    if (iso.isNullOrBlank()) return null
    return try {
        Instant.parse(iso.trim()).toEpochMilli()
    } catch (_: Exception) {
        null
    }
}

/** 把 ISO 时间格式化为本地时间文本；解析失败返回原串（或空串）。 */
fun formatIsoLocal(iso: String?, pattern: String = "MM-dd HH:mm"): String {
    if (iso.isNullOrBlank()) return ""
    return try {
        DateTimeFormatter.ofPattern(pattern).withZone(ZoneId.systemDefault()).format(Instant.parse(iso.trim()))
    } catch (_: Exception) {
        iso
    }
}

/** 把毫秒时间戳格式化为本地时间文本；空值返回 "—"。 */
fun formatMillisLocal(millis: Long?, pattern: String = "HH:mm:ss"): String {
    if (millis == null || millis <= 0L) return "—"
    return try {
        DateTimeFormatter.ofPattern(pattern).withZone(ZoneId.systemDefault()).format(Instant.ofEpochMilli(millis))
    } catch (_: Exception) {
        "—"
    }
}
