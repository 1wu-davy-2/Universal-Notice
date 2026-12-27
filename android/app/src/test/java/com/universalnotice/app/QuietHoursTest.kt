package com.universalnotice.app

import com.universalnotice.app.util.QuietHoursValidator
import com.universalnotice.app.util.buildQuietHoursPatch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.1：免打扰时段 HH:MM 校验、空值校验与 PATCH body 构造。 */
class QuietHoursTest {

    @Test
    fun acceptsValidHhmm() {
        assertTrue(QuietHoursValidator.isValidHhmm("23:00"))
        assertTrue(QuietHoursValidator.isValidHhmm("09:30"))
        assertTrue(QuietHoursValidator.isValidHhmm("00:00"))
        assertTrue(QuietHoursValidator.isValidHhmm("23:59"))
    }

    @Test
    fun rejectsInvalidHhmm() {
        assertFalse(QuietHoursValidator.isValidHhmm("24:00"))
        assertFalse(QuietHoursValidator.isValidHhmm("12:60"))
        assertFalse(QuietHoursValidator.isValidHhmm("9:30"))
        assertFalse(QuietHoursValidator.isValidHhmm(""))
        assertFalse(QuietHoursValidator.isValidHhmm(null))
        assertFalse(QuietHoursValidator.isValidHhmm("abc"))
    }

    @Test
    fun validatePassesForCompleteInput() {
        assertNull(QuietHoursValidator.validate("23:00", "09:30", "Asia/Shanghai"))
    }

    @Test
    fun validateRejectsBlankTimezone() {
        val err = QuietHoursValidator.validate("23:00", "09:30", "  ")
        assertTrue(err != null && err.contains("时区"))
    }

    @Test
    fun validateRejectsBadStartAndEnd() {
        assertTrue(QuietHoursValidator.validate("24:00", "09:30", "Asia/Shanghai")?.contains("开始") == true)
        assertTrue(QuietHoursValidator.validate("23:00", "12:60", "Asia/Shanghai")?.contains("结束") == true)
    }

    @Test
    fun patchKeepsValuesAndNullsBlanks() {
        val patch = buildQuietHoursPatch(enabled = true, start = "23:00", end = "  ", timezone = "")
        assertEquals(true, patch.enabled)
        assertEquals("23:00", patch.start)
        assertNull(patch.end)
        assertNull(patch.timezone)
    }
}
