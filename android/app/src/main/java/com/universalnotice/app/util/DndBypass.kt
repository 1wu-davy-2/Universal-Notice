package com.universalnotice.app.util

/**
 * 系统勿扰（DND）放行范围配置（v1.3）。
 *
 * 纯 Kotlin 对象，不引用任何 Android 框架类，可直接 JVM 单测。
 * 渠道 id 与 [com.universalnotice.app.notify.NotificationHelper] 的四个消息渠道保持一致：
 * messages_low / messages_default / messages_high / messages_urgent。
 */
object DndBypass {

    /** 仅紧急消息（默认）：urgent 渠道在勿扰时可弹出。 */
    const val MODE_URGENT = "urgent"

    /** 高优先级及以上：high + urgent 渠道可在勿扰时弹出。 */
    const val MODE_HIGH = "high"

    /** 全部消息：low / default / high / urgent 渠道均可在勿扰时弹出。 */
    const val MODE_ALL = "all"

    const val DEFAULT_MODE = MODE_URGENT

    /** 归一化模式：null / 空白 / 未知值一律回退到 [MODE_URGENT]。 */
    fun normalizeMode(raw: String?): String = when (raw?.trim()?.lowercase()) {
        MODE_HIGH -> MODE_HIGH
        MODE_ALL -> MODE_ALL
        else -> MODE_URGENT
    }

    /** 当前放行范围内、需要 setBypassDnd(true) 的渠道 id 列表。 */
    fun channelsFor(mode: String?): List<String> = when (normalizeMode(mode)) {
        MODE_HIGH -> listOf(CHANNEL_HIGH, CHANNEL_URGENT)
        MODE_ALL -> listOf(CHANNEL_LOW, CHANNEL_DEFAULT, CHANNEL_HIGH, CHANNEL_URGENT)
        else -> listOf(CHANNEL_URGENT)
    }

    /** 模式展示文案（设置页单选标签）。 */
    fun modeLabel(mode: String): String = when (normalizeMode(mode)) {
        MODE_HIGH -> "高优先级及以上"
        MODE_ALL -> "全部消息"
        else -> "仅紧急消息"
    }

    /** 模式说明小字。 */
    fun modeHint(mode: String): String = when (normalizeMode(mode)) {
        MODE_HIGH -> "高优先级与紧急消息可在勿扰时弹出"
        MODE_ALL -> "所有消息均可在勿扰时弹出"
        else -> "仅验证码 / 紧急告警等 urgent 消息可在勿扰时弹出"
    }

    // 渠道 id 字面量（与 NotificationHelper 对齐；此处不引用 Android 类，保持纯 JVM 可测）
    private const val CHANNEL_LOW = "messages_low"
    private const val CHANNEL_DEFAULT = "messages_default"
    private const val CHANNEL_HIGH = "messages_high"
    private const val CHANNEL_URGENT = "messages_urgent"
}
