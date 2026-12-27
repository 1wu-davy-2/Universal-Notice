package com.universalnotice.app

import com.universalnotice.app.util.ReconnectPolicy
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** WS 重连退避序列与 ±20% 抖动校验。 */
class ReconnectPolicyTest {

    @Test
    fun backoffSequenceMatchesContract() {
        val expected = listOf(1000L, 2000L, 4000L, 8000L, 16000L, 30000L, 60000L)
        for (attempt in 1..7) {
            assertEquals(expected[attempt - 1], ReconnectPolicy.baseDelayMs(attempt))
        }
    }

    @Test
    fun backoffCapsAtSixtySeconds() {
        assertEquals(60_000L, ReconnectPolicy.baseDelayMs(8))
        assertEquals(60_000L, ReconnectPolicy.baseDelayMs(100))
    }

    @Test
    fun backoffClampsInvalidAttempt() {
        assertEquals(1_000L, ReconnectPolicy.baseDelayMs(0))
        assertEquals(1_000L, ReconnectPolicy.baseDelayMs(-3))
    }

    @Test
    fun jitterStaysWithinPlusMinusTwentyPercent() {
        val base = 10_000L
        val low = ReconnectPolicy.jitterMs(base, 0.0)
        val high = ReconnectPolicy.jitterMs(base, 1.0)
        assertEquals(8_000L, low)
        assertEquals(12_000L, high)
        val randoms = listOf(0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)
        for (random in randoms) {
            val jittered = ReconnectPolicy.jitterMs(base, random)
            assertTrue(jittered in 8_000L..12_000L)
        }
    }

    @Test
    fun jitterHasFloorOf200Millis() {
        assertEquals(200L, ReconnectPolicy.jitterMs(100L, 0.0))
    }
}
