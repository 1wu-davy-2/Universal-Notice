package com.universalnotice.app.util

/**
 * 通知 ID 与 PendingIntent requestCode 分配规则（纯 Kotlin，可 JVM 单测）。
 *
 * 背景：消息通知 ID = `message.seq.toInt()`（SQLite 自增从 1 开始），因此：
 * 1. 常驻连接通知必须使用一个落在消息 seq 区间之外的固定 ID，否则第一条消息（seq=1）
 *    会在通知栏顶替常驻连接通知（同 ID `notify` 互相替换）；
 * 2. PendingIntent requestCode 必须按消息派生，避免多条通知共用同一 requestCode 时
 *    `FLAG_UPDATE_CURRENT` 互相覆盖 extras（复制验证码 / 打开链接 / 点击通知深链）。
 */
object NotifyIds {

    /** 常驻前台服务通知 ID：高位固定值，不会与自增 seq 冲突。 */
    const val CONNECTION_NOTIFICATION_ID: Int = 0x7F0F0001

    /** 连接常驻通知两个 PendingIntent 的 requestCode（独立于消息动作区间）。 */
    const val CONNECTION_PENDING_OPEN: Int = 300_000_001
    const val CONNECTION_PENDING_STOP: Int = 300_000_002

    private const val COPY_PREFIX: Int = 1_000_000_000
    private const val OPEN_PREFIX: Int = 1_500_000_000

    /** 由 seq 派生 0..268,435,455 的槽位值（26 位哈希，避免取模导致跨消息撞号）。 */
    private fun seqSlot(seq: Long, slot: Int): Int {
        val h = ((seq xor (seq ushr 16)) and 0x3FFF_FFFF).toInt()
        return h * 4 + slot
    }

    /** 点击通知深链 PendingIntent（MainActivity）。 */
    fun contentRequestCode(seq: Long): Int = seqSlot(seq, 0)

    /** 复制动作 PendingIntent（CopyActivity）。 */
    fun copyRequestCode(seq: Long, index: Int): Int = COPY_PREFIX + seqSlot(seq, index)

    /** 打开链接动作 PendingIntent（系统浏览器）。 */
    fun openRequestCode(seq: Long, index: Int): Int = OPEN_PREFIX + seqSlot(seq, index)
}
