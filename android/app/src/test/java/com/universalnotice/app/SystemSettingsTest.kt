package com.universalnotice.app

import com.universalnotice.app.util.SystemSettingsLabels
import org.junit.Assert.assertEquals
import org.junit.Test

/** v1.2：系统设置状态文案纯函数（不引用 Android 框架类）。 */
class SystemSettingsTest {

    @Test
    fun notificationLabels() {
        assertEquals(SystemSettingsLabels.NOTIFICATION_ENABLED, SystemSettingsLabels.notificationLabel(true))
        assertEquals(SystemSettingsLabels.NOTIFICATION_DISABLED, SystemSettingsLabels.notificationLabel(false))
    }

    @Test
    fun dndLabels() {
        assertEquals(SystemSettingsLabels.DND_ALLOWED, SystemSettingsLabels.dndLabel(true))
        assertEquals(SystemSettingsLabels.DND_DENIED, SystemSettingsLabels.dndLabel(false))
    }

    @Test
    fun batteryLabels() {
        assertEquals(SystemSettingsLabels.BATTERY_UNRESTRICTED, SystemSettingsLabels.batteryLabel(true))
        assertEquals(SystemSettingsLabels.BATTERY_RESTRICTED, SystemSettingsLabels.batteryLabel(false))
    }
}
