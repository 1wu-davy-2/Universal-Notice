package com.universalnotice.app

import com.universalnotice.app.util.DndBypass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.3：勿扰放行范围纯逻辑（不引用 Android 框架类）。 */
class DndBypassTest {

    @Test
    fun normalizeMode_fallsBackToUrgent() {
        assertEquals(DndBypass.MODE_URGENT, DndBypass.normalizeMode(null))
        assertEquals(DndBypass.MODE_URGENT, DndBypass.normalizeMode(""))
        assertEquals(DndBypass.MODE_URGENT, DndBypass.normalizeMode("   "))
        assertEquals(DndBypass.MODE_URGENT, DndBypass.normalizeMode("unknown"))
        assertEquals(DndBypass.MODE_URGENT, DndBypass.normalizeMode("urgent"))
    }

    @Test
    fun normalizeMode_acceptsCaseAndWhitespace() {
        assertEquals(DndBypass.MODE_HIGH, DndBypass.normalizeMode("HIGH"))
        assertEquals(DndBypass.MODE_HIGH, DndBypass.normalizeMode(" high "))
        assertEquals(DndBypass.MODE_ALL, DndBypass.normalizeMode("ALL"))
        assertEquals(DndBypass.MODE_ALL, DndBypass.normalizeMode(" all "))
    }

    @Test
    fun channelsFor_urgent() {
        assertEquals(listOf("messages_urgent"), DndBypass.channelsFor(DndBypass.MODE_URGENT))
        assertEquals(listOf("messages_urgent"), DndBypass.channelsFor(null))
        assertEquals(listOf("messages_urgent"), DndBypass.channelsFor("nope"))
    }

    @Test
    fun channelsFor_high() {
        assertEquals(
            listOf("messages_high", "messages_urgent"),
            DndBypass.channelsFor(DndBypass.MODE_HIGH)
        )
    }

    @Test
    fun channelsFor_all() {
        assertEquals(
            listOf("messages_low", "messages_default", "messages_high", "messages_urgent"),
            DndBypass.channelsFor(DndBypass.MODE_ALL)
        )
    }

    @Test
    fun modeLabel() {
        assertEquals("仅紧急消息", DndBypass.modeLabel(DndBypass.MODE_URGENT))
        assertEquals("高优先级及以上", DndBypass.modeLabel(DndBypass.MODE_HIGH))
        assertEquals("全部消息", DndBypass.modeLabel(DndBypass.MODE_ALL))
        assertEquals("仅紧急消息", DndBypass.modeLabel(""))
    }

    @Test
    fun modeHint_nonEmpty() {
        assertTrue(DndBypass.modeHint(DndBypass.MODE_URGENT).isNotBlank())
        assertTrue(DndBypass.modeHint(DndBypass.MODE_HIGH).isNotBlank())
        assertTrue(DndBypass.modeHint(DndBypass.MODE_ALL).isNotBlank())
    }
}
