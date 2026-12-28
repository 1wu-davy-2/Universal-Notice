package com.universalnotice.app.notify

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import com.universalnotice.app.CopyActivity
import com.universalnotice.app.MainActivity
import com.universalnotice.app.R
import com.universalnotice.app.data.ActionDto
import com.universalnotice.app.data.AppJson
import com.universalnotice.app.data.MessageDto
import com.universalnotice.app.data.MessageSourceDto
import com.universalnotice.app.service.NoticeService
import com.universalnotice.app.util.DndBypass
import com.universalnotice.app.util.NotifyIds
import com.universalnotice.app.util.PlainText
import com.universalnotice.app.util.SystemSettings
import com.universalnotice.app.util.isHttpUrl
import com.universalnotice.app.util.nowIso
import com.universalnotice.app.util.parseIsoMillis

/**
 * 通知渠道创建、发通知、取消、构建 actions、纯文本摘要。
 *
 * 渠道（docs/02 §5）：
 *   messages_low      IMPORTANCE_LOW     低优先级通知   priority 1–2
 *   messages_default  IMPORTANCE_DEFAULT 普通通知       priority 3
 *   messages_high     IMPORTANCE_HIGH    高优先级通知   priority 4
 *   messages_urgent   IMPORTANCE_HIGH    紧急通知       priority 5（可绕过勿扰）
 *   connection        IMPORTANCE_LOW     连接状态（不显示角标）
 */
object NotificationHelper {

    private const val TAG = "NotificationHelper"

    const val CHANNEL_LOW = "messages_low"
    const val CHANNEL_DEFAULT = "messages_default"
    const val CHANNEL_HIGH = "messages_high"
    const val CHANNEL_URGENT = "messages_urgent"
    const val CHANNEL_CONNECTION = "connection"

    /**
     * 常驻连接通知 ID。消息通知 ID = `msg.seq.toInt()`（自增从 1 开始），
     * 此处取高位固定值（见 [NotifyIds]），保证不与任何消息 seq 冲突。
     */
    const val CONNECTION_NOTIFICATION_ID: Int = NotifyIds.CONNECTION_NOTIFICATION_ID

    private const val DEFAULT_COLOR = 0xFFFF6900.toInt()
    private const val SUMMARY_MAX = 1500
    private const val PREVIEW_MAX = 160

    // ------------------------------------------------------------ 渠道

    fun ensureChannels(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        try {
            val nm = context.getSystemService(NotificationManager::class.java) ?: return
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_LOW, "低优先级通知", NotificationManager.IMPORTANCE_LOW)
            )
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_DEFAULT, "普通通知", NotificationManager.IMPORTANCE_DEFAULT)
            )
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_HIGH, "高优先级通知", NotificationManager.IMPORTANCE_HIGH)
            )
            val urgent = NotificationChannel(CHANNEL_URGENT, "紧急通知", NotificationManager.IMPORTANCE_HIGH)
            urgent.lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            try {
                urgent.setBypassDnd(true)
            } catch (e: Exception) {
                Log.w(TAG, "urgent channel bypassDnd failed: ${e.message}")
            }
            nm.createNotificationChannel(urgent)
            val conn = NotificationChannel(CHANNEL_CONNECTION, "连接状态", NotificationManager.IMPORTANCE_LOW)
            conn.setShowBadge(false)
            conn.lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            nm.createNotificationChannel(conn)
        } catch (e: Exception) {
            Log.w(TAG, "ensureChannels failed: ${e.message}")
        }
    }

    /**
     * 按放行范围更新四个消息渠道的「绕过勿扰（bypassDnd）」与锁屏可见性。
     *
     * - 先 [ensureChannels]；未获得勿扰豁免权限时直接返回 false，不改动任何渠道；
     * - 有权限时对 low / default / high / urgent 逐一：`setBypassDnd(include)` +
     *   `VISIBILITY_PUBLIC`，再 `createNotificationChannel` 写回系统；
     * - 全程 try/catch，异常返回 false，不抛到 UI。
     *
     * @return true 表示已按当前模式写入渠道；false 表示未授权 / 系统版本不足 / 写入失败。
     */
    fun applyDndBypass(context: Context, mode: String): Boolean {
        ensureChannels(context)
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return false
        return try {
            val nm = context.getSystemService(NotificationManager::class.java) ?: return false
            if (!SystemSettings.isNotificationPolicyAccessGranted(context)) return false
            val include = DndBypass.channelsFor(mode).toSet()
            val defs = listOf<Triple<String, String, Int>>(
                Triple(CHANNEL_LOW, "低优先级通知", NotificationManager.IMPORTANCE_LOW),
                Triple(CHANNEL_DEFAULT, "普通通知", NotificationManager.IMPORTANCE_DEFAULT),
                Triple(CHANNEL_HIGH, "高优先级通知", NotificationManager.IMPORTANCE_HIGH),
                Triple(CHANNEL_URGENT, "紧急通知", NotificationManager.IMPORTANCE_HIGH)
            )
            defs.forEach { (id, name, importance) ->
                val channel = nm.getNotificationChannel(id)
                    ?: NotificationChannel(id, name, importance)
                channel.setBypassDnd(id in include)
                channel.lockscreenVisibility = Notification.VISIBILITY_PUBLIC
                nm.createNotificationChannel(channel)
            }
            true
        } catch (e: Exception) {
            Log.w(TAG, "applyDndBypass failed: ${e.message}")
            false
        }
    }

    fun channelForPriority(priority: Int): String = when {
        priority <= 2 -> CHANNEL_LOW
        priority == 3 -> CHANNEL_DEFAULT
        priority == 5 -> CHANNEL_URGENT
        else -> CHANNEL_HIGH
    }

    /** 参与验证码提取的正文：image 格式正文是图片 URL，不参与提取，避免路径被误判为编码。 */
    private fun extractableBody(msg: MessageDto): String =
        if (PlainText.normalizeFormat(msg.format) == "image") "" else PlainText.summary(msg.body, msg.format)

    fun parseColorSafe(hex: String?): Int {
        if (hex.isNullOrBlank()) return DEFAULT_COLOR
        return try {
            Color.parseColor(hex.trim())
        } catch (_: Exception) {
            DEFAULT_COLOR
        }
    }

    // ------------------------------------------------------------ 连接常驻通知

    /** 前台服务常驻通知（高位固定 ID，渠道 connection，静音常驻）。 */
    fun buildConnectionNotification(context: Context): Notification {
        val openIntent = Intent(context, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        val openPending = PendingIntent.getActivity(
            context,
            NotifyIds.CONNECTION_PENDING_OPEN,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val stopIntent = Intent(context, NoticeService::class.java).apply {
            action = NoticeService.ACTION_STOP
        }
        val stopPending = PendingIntent.getService(
            context,
            NotifyIds.CONNECTION_PENDING_STOP,
            stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(context, CHANNEL_CONNECTION)
            .setSmallIcon(R.drawable.ic_stat_notice)
            .setContentTitle("万能通知")
            .setContentText("正在保持连接（点击打开）")
            .setOngoing(true)
            .setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setContentIntent(openPending)
            .addAction(R.drawable.ic_stat_notice, "断开", stopPending)
            .build()
    }

    // ------------------------------------------------------------ 消息通知

    /**
     * 解析要展示的通知按钮（最多 3 个）：
     * 1) 优先用 msg.actions（copy 保留，open 仅允许 http/https）
     * 2) 为空且 msg.code 非空 → 「复制验证码」
     * 3) 仍为空 → CodeExtractor 正则从 title + 正文摘要里提取到才加「复制验证码」
     */
    fun resolveActions(msg: MessageDto): List<ActionDto> {
        val fromMsg = msg.actions.asSequence()
            .filter { it.label.isNotBlank() && it.value.isNotBlank() }
            .filter { it.type == "copy" || (it.type == "open" && isHttpUrl(it.value)) }
            .take(3)
            .toList()
        if (fromMsg.isNotEmpty()) return fromMsg

        val code = CodeExtractor.extractFor(
            msg.code,
            msg.title,
            extractableBody(msg)
        ).orEmpty()
        if (code.isNotEmpty()) {
            return listOf(ActionDto(type = "copy", label = "复制验证码", value = code))
        }
        return emptyList()
    }

    /** 发送一条消息通知（通知 ID = msg.seq.toInt()）。未授权通知时静默返回。 */
    fun showMessage(context: Context, msg: MessageDto, reAlert: Boolean = false) {
        if (msg.seq <= 0L || msg.id.isEmpty()) return
        val enabled = try {
            NotificationManagerCompat.from(context).areNotificationsEnabled()
        } catch (_: Exception) {
            false
        }
        if (!enabled) return

        try {
            val source = msg.source ?: MessageSourceDto()
            val icon = source.icon.ifBlank { "📣" }
            val sourceName = source.name.ifBlank { "通知" }
            val title = icon + " " + sourceName + if (msg.title.isNotBlank()) " · ${msg.title}" else ""

            val fullText = if (PlainText.normalizeFormat(msg.format) == "image") {
                // image 正文是图片 URL，BigText 摘要按契约展示 `[图片] <title>`
                PlainText.messageSummary(msg.body, msg.title, msg.format, SUMMARY_MAX)
            } else {
                PlainText.notifySummary(msg.body, msg.format)
            }
            val extractedCode = CodeExtractor.extractFor(
                msg.code,
                msg.title,
                extractableBody(msg)
            ).orEmpty()
            // 提取到验证码时正文首行优先展示「验证码：<code>」，其次为原有摘要；image 摘要不回归
            val bigText = if (extractedCode.isNotEmpty()) {
                PlainText.truncate(
                    "验证码：$extractedCode\n${fullText.ifEmpty { msg.title }}",
                    SUMMARY_MAX
                )
            } else {
                fullText.ifEmpty { msg.title }
            }
            val baseShort = PlainText.preview(fullText.ifEmpty { msg.title }, PREVIEW_MAX)
            val shortText = if (extractedCode.isNotEmpty()) {
                PlainText.preview("验证码 $extractedCode · $baseShort", PREVIEW_MAX)
            } else {
                baseShort
            }

            val notificationId = msg.seq.toInt()
            val channel = channelForPriority(msg.priority)
            val whenMs = parseIsoMillis(msg.updatedAt) ?: parseIsoMillis(msg.createdAt) ?: System.currentTimeMillis()

            // 点击通知 → 深链 unotify://message/{id}
            val contentIntent = Intent(
                Intent.ACTION_VIEW,
                Uri.parse("unotify://message/${msg.id}"),
                context,
                MainActivity::class.java
            ).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            }
            val contentPending = PendingIntent.getActivity(
                context,
                NotifyIds.contentRequestCode(msg.seq),
                contentIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )

            val priorityCompat = when {
                msg.priority <= 2 -> NotificationCompat.PRIORITY_LOW
                msg.priority == 3 -> NotificationCompat.PRIORITY_DEFAULT
                else -> NotificationCompat.PRIORITY_HIGH
            }

            val builder = NotificationCompat.Builder(context, channel)
                .setSmallIcon(R.drawable.ic_stat_notice)
                .setContentTitle(title)
                .setContentText(shortText)
                .setStyle(NotificationCompat.BigTextStyle().bigText(bigText))
                .setColor(parseColorSafe(source.color))
                .setAutoCancel(true)
                .setOnlyAlertOnce(!reAlert)
                .setCategory(NotificationCompat.CATEGORY_MESSAGE)
                .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
                .setPriority(priorityCompat)
                .setShowWhen(true)
                .setWhen(whenMs)
                .setContentIntent(contentPending)

            val actions = resolveActions(msg)
            actions.forEachIndexed { index, action ->
                if (action.type == "open") {
                    if (!isHttpUrl(action.value)) return@forEachIndexed
                    val openIntent = Intent(Intent.ACTION_VIEW, Uri.parse(action.value.trim())).apply {
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    val pi = PendingIntent.getActivity(
                        context,
                        NotifyIds.openRequestCode(msg.seq, index),
                        openIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                    )
                    builder.addAction(R.drawable.ic_stat_notice, action.label.ifBlank { "打开" }, pi)
                } else {
                    // copy：PendingIntent.getActivity → CopyActivity（透明 Activity 在前台写剪贴板）
                    val copyIntent = CopyActivity.intent(context, action.label, action.value)
                    val pi = PendingIntent.getActivity(
                        context,
                        NotifyIds.copyRequestCode(msg.seq, index),
                        copyIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                    )
                    builder.addAction(R.drawable.ic_stat_notice, action.label.ifBlank { "复制" }, pi)
                }
            }

            NotificationManagerCompat.from(context).notify(notificationId, builder.build())
        } catch (e: SecurityException) {
            Log.w(TAG, "notify failed (permission): ${e.message}")
        } catch (e: Exception) {
            Log.w(TAG, "notify failed: ${e.message}")
        }
    }

    /** 取消某条消息的通知（message_delete / 删除消息时）。 */
    fun cancel(context: Context, seq: Long) {
        if (seq <= 0L) return
        try {
            NotificationManagerCompat.from(context).cancel(seq.toInt())
        } catch (e: Exception) {
            Log.w(TAG, "cancel failed: ${e.message}")
        }
    }

    /**
     * 设置页「发送测试通知」：本地发一条演示消息（含 copy 动作），用于验证通知与复制链路。
     * 通知 ID 用秒级时间戳（避开真实消息 seq 区间）。
     */
    fun showTestNotification(context: Context) {
        ensureChannels(context)
        val seq = System.currentTimeMillis() / 1000L
        val now = nowIso()
        val demo = MessageDto(
            id = "LOCALTEST$seq",
            seq = seq,
            source = MessageSourceDto(id = 0, slug = "test", name = "测试来源", icon = "🧪", color = "#FF6900"),
            title = "测试通知",
            body = "**通知链路正常**：点击下方「复制验证码」按钮试试。\n\n- 验证码：`123456`\n- 这是本机发出的演示通知",
            format = "markdown",
            priority = 4,
            tags = listOf("测试"),
            actions = listOf(ActionDto(type = "copy", label = "复制验证码", value = "123456")),
            code = "123456",
            createdAt = now,
            updatedAt = now
        )
        showMessage(context, demo)
    }

    /** 调试用：把消息转成 JSON（不用于业务逻辑）。 */
    fun debugJson(msg: MessageDto): String = try {
        AppJson.encodeToString(MessageDto.serializer(), msg)
    } catch (_: Exception) {
        ""
    }
}
