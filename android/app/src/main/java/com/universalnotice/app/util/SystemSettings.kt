package com.universalnotice.app.util

import android.annotation.SuppressLint
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import android.widget.Toast
import androidx.core.app.NotificationManagerCompat

/**
 * 系统设置状态读取与跳转封装（v1.2）。
 *
 * 分两层：
 * - [SystemSettingsLabels]：纯 Kotlin 文案 / 状态判定，不引用 Android 框架类，可 JVM 单测；
 * - [SystemSettings]：需要 Context 的状态读取与 Intent 构造，全部 try/catch 兜底，
 *   跳转失败时回退到更上层设置页，不抛异常到 UI。
 *
 * API 级别：minSdk 26；下列设置项均在 API 23–26 区间可用，运行时仍逐处 try/catch。
 */
object SystemSettingsLabels {

    const val NOTIFICATION_ENABLED = "已开启"
    const val NOTIFICATION_DISABLED = "已关闭"
    const val DND_ALLOWED = "已允许打扰"
    const val DND_DENIED = "未允许"
    const val BATTERY_UNRESTRICTED = "无限制"
    const val BATTERY_RESTRICTED = "受限制"

    fun notificationLabel(enabled: Boolean): String =
        if (enabled) NOTIFICATION_ENABLED else NOTIFICATION_DISABLED

    fun dndLabel(granted: Boolean): String =
        if (granted) DND_ALLOWED else DND_DENIED

    fun batteryLabel(ignoring: Boolean): String =
        if (ignoring) BATTERY_UNRESTRICTED else BATTERY_RESTRICTED
}

object SystemSettings {

    /** 与 NotificationHelper.CHANNEL_URGENT 对齐（紧急通知渠道 id）。 */
    const val CHANNEL_URGENT_ID = "messages_urgent"

    private const val FAIL_MSG = "请手动到系统设置里打开"

    // ------------------------------------------------------------ 状态读取

    /** 通知是否开启（Android 13+ 运行时权限之外的系统通知开关）。 */
    fun areNotificationsEnabled(context: Context): Boolean = try {
        NotificationManagerCompat.from(context).areNotificationsEnabled()
    } catch (_: Exception) {
        false
    }

    /** 是否获得勿扰模式豁免（可在 DND 下弹出紧急通知）。 */
    fun isNotificationPolicyAccessGranted(context: Context): Boolean = try {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
            ?: return false
        nm.isNotificationPolicyAccessGranted
    } catch (_: Exception) {
        false
    }

    /** 是否被加入电池优化白名单（忽略电池优化）。 */
    fun isIgnoringBatteryOptimizations(context: Context): Boolean = try {
        val pm = context.getSystemService(Context.POWER_SERVICE) as? PowerManager ?: return false
        pm.isIgnoringBatteryOptimizations(context.packageName)
    } catch (_: Exception) {
        false
    }

    // ------------------------------------------------------------ 系统设置跳转

    /** 本应用通知设置页（API 26）。 */
    fun openAppNotificationSettings(context: Context) {
        val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
            putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        }
        launchSafely(context, intent)
    }

    /** 勿扰模式豁免列表页（API 23）。 */
    fun openNotificationPolicyAccessSettings(context: Context) {
        val intent = Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS)
        launchSafely(context, intent)
    }

    /**
     * 紧急通知渠道详情页（API 26）；找不到渠道页时回退到本应用通知设置页。
     */
    fun openUrgentChannelSettings(context: Context) {
        val channelIntent = Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).apply {
            putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
            putExtra(Settings.EXTRA_CHANNEL_ID, CHANNEL_URGENT_ID)
        }
        launchSafely(context, channelIntent) {
            openAppNotificationSettings(context)
        }
    }

    /**
     * 请求忽略电池优化：优先系统弹窗（ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS，
     * 需 manifest 声明 REQUEST_IGNORE_BATTERY_OPTIMIZATIONS），异常回退电池优化列表页。
     */
    @SuppressLint("BatteryLife")
    fun requestIgnoreBatteryOptimizations(context: Context) {
        try {
            val direct = Intent(
                Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                Uri.parse("package:${context.packageName}")
            )
            context.startActivity(direct.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Exception) {
            try {
                val fallback = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                context.startActivity(fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            } catch (_: Exception) {
                Toast.makeText(context, FAIL_MSG, Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun launchSafely(context: Context, intent: Intent, onFail: (() -> Unit)? = null) {
        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Exception) {
            onFail?.invoke() ?: Toast.makeText(context, FAIL_MSG, Toast.LENGTH_SHORT).show()
        }
    }
}
