package com.universalnotice.app.ui

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.widget.Toast
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

/**
 * HyperOS（小米澎湃 OS / MIUI）保活设置指引：
 * 逐条列出需要打开的开关，并提供 4 个跳转按钮（全部 try/catch，失败 Toast「请手动到系统设置里打开」）。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HyperOsGuideScreen(onBack: (() -> Unit)? = null) {
    val context = LocalContext.current

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("HyperOS 设置指引") },
                navigationIcon = {
                    if (onBack != null) {
                        IconButton(onClick = onBack) {
                            Icon(imageVector = Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                        }
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            Text(
                text = "按下面顺序逐项设置，通知才能长期稳定送达（部分系统路径名称略有差异）。",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(16.dp))

            StepItem(
                index = "1",
                title = "通知权限",
                body = "设置 → 应用设置 → 应用管理 → 万能通知 → 通知管理：打开「允许通知」，并打开「悬浮通知」「锁屏通知」；进入「低优先级通知 / 普通通知 / 高优先级通知」渠道，把提示方式设为「响铃/横幅」并允许锁屏显示。"
            )
            StepItem(
                index = "2",
                title = "省电策略",
                body = "设置 → 应用设置 → 应用管理 → 万能通知 → 省电策略 → 选择「无限制」（不要选「智能限制」或「限制后台」）。"
            )
            StepItem(
                index = "3",
                title = "自启动",
                body = "设置 → 应用设置 → 应用管理 → 万能通知 → 自启动 → 打开；或：手机管家 → 应用管理 → 权限 → 自启动管理 → 允许「万能通知」自启动。"
            )
            StepItem(
                index = "4",
                title = "锁定后台",
                body = "打开「万能通知」后返回桌面，进入多任务（最近任务）界面，长按或下拉「万能通知」卡片选择「加锁」，避免一键清理时被杀死。"
            )
            StepItem(
                index = "5",
                title = "忽略电池优化",
                body = "点击下方「忽略电池优化」按钮，在系统弹窗中选择「允许」，让系统不再休眠本应用的后台连接。"
            )
            StepItem(
                index = "6",
                title = "重启后生效",
                body = "以上设置完成后，建议重启一次手机；重启后打开一次应用确认连接状态为「已连接」。"
            )
            StepItem(
                index = "7",
                title = "仍然收不到？",
                body = "检查：① 「保持后台连接」开关是否打开（设置页）；② 通知权限是否允许；③ 多任务里应用是否被清理；④ 是否关闭了「省电模式 / 超级省电」。"
            )

            Spacer(Modifier.height(20.dp))

            Button(
                onClick = { openNotificationSettings(context) },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("打开通知设置")
            }
            Spacer(Modifier.height(10.dp))
            OutlinedButton(
                onClick = { requestIgnoreBatteryOptimization(context) },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("忽略电池优化")
            }
            Spacer(Modifier.height(10.dp))
            OutlinedButton(
                onClick = { openAppDetails(context) },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("打开应用详情")
            }
            Spacer(Modifier.height(10.dp))
            OutlinedButton(
                onClick = { openMiuiAutoStart(context) },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("尝试打开 MIUI 自启动")
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun StepItem(index: String, title: String, body: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(bottom = 14.dp)
    ) {
        Text(
            text = "$index. $title",
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.SemiBold
        )
        Spacer(Modifier.height(2.dp))
        Text(
            text = body,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

// ------------------------------------------------------------------ 系统设置跳转

private const val FAIL_MSG = "请手动到系统设置里打开"

private fun launchSafely(context: Context, intent: Intent) {
    try {
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: Exception) {
        Toast.makeText(context, FAIL_MSG, Toast.LENGTH_SHORT).show()
    }
}

/** 应用通知设置（ACTION_APP_NOTIFICATION_SETTINGS）。 */
private fun openNotificationSettings(context: Context) {
    val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
        putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
    }
    launchSafely(context, intent)
}

/**
 * 忽略电池优化：
 * 优先 ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS（需 manifest 声明 REQUEST_IGNORE_BATTERY_OPTIMIZATIONS），
 * 异常时回退 ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS（列表页）。
 */
private fun requestIgnoreBatteryOptimization(context: Context) {
    try {
        val direct = Intent(
            Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
            Uri.parse("package:${context.packageName}")
        )
        context.startActivity(direct.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: Exception) {
        try {
            val fallback = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
            context.startActivity(fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e2: Exception) {
            Toast.makeText(context, FAIL_MSG, Toast.LENGTH_SHORT).show()
        }
    }
}

/** 应用详情（ACTION_APPLICATION_DETAILS_SETTINGS）。 */
private fun openAppDetails(context: Context) {
    val intent = Intent(
        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
        Uri.parse("package:${context.packageName}")
    )
    launchSafely(context, intent)
}

/** 尝试跳 MIUI / HyperOS 自启动页，依次尝试多个入口，全部失败则 Toast。 */
private fun openMiuiAutoStart(context: Context) {
    val candidates = ArrayList<Intent>()
    try {
        candidates.add(Intent().setComponent(ComponentName("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity")))
    } catch (_: Exception) {
    }
    try {
        candidates.add(Intent("miui.intent.action.OP_AUTO_START").addCategory(Intent.CATEGORY_DEFAULT))
    } catch (_: Exception) {
    }
    try {
        candidates.add(Intent().setComponent(ComponentName("com.miui.securitycenter", "com.miui.securitycenter.MainActivity")))
    } catch (_: Exception) {
    }
    try {
        candidates.add(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}")))
    } catch (_: Exception) {
    }
    for (intent in candidates) {
        try {
            context.startActivity(Intent(intent).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return
        } catch (_: Exception) {
            // 尝试下一个入口
        }
    }
    Toast.makeText(context, FAIL_MSG, Toast.LENGTH_SHORT).show()
}
