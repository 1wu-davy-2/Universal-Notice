package com.universalnotice.app.util

/**
 * WS 断线重连退避策略（纯 Kotlin，可 JVM 单测）。
 * 退避序列：1, 2, 4, 8, 16, 30, 60 秒，封顶 60s；抖动 ±20%（系数 0.8–1.2）。
 * 契约：contracts/ws-protocol.md §3 第 4 条；docs/02 §5「WebSocket」。
 */
object ReconnectPolicy {

    val BACKOFF_SECONDS: LongArray = longArrayOf(1, 2, 4, 8, 16, 30, 60)

    /** 第 attempt 次重连的基础等待毫秒数（attempt 从 1 开始；越界按首尾档位封顶）。 */
    fun baseDelayMs(attempt: Int): Long {
        val index = (attempt - 1).coerceIn(0, BACKOFF_SECONDS.size - 1)
        return BACKOFF_SECONDS[index] * 1000L
    }

    /**
     * 抖动后的等待毫秒数。
     * @param random 0.0..1.0 的随机值（生产用 `Random.nextDouble()`，测试可固定）。
     */
    fun jitterMs(baseMs: Long, random: Double): Long {
        val factor = 0.8 + random.coerceIn(0.0, 1.0) * 0.4
        return (baseMs * factor).toLong().coerceAtLeast(200L)
    }
}
