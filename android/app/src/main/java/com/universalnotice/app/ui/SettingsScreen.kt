package com.universalnotice.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import android.widget.Toast
import androidx.compose.foundation.text.KeyboardOptions
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.universalnotice.app.notify.NotificationHelper
import com.universalnotice.app.service.ConnState
import com.universalnotice.app.util.DndBypass
import com.universalnotice.app.util.SystemSettings
import com.universalnotice.app.util.SystemSettingsLabels
import com.universalnotice.app.util.formatMillisLocal

/**
 * 设置页：服务器 / 账号 / 连接状态 / 最后收帧时间；
 * 「保持后台连接」开关；「重新连接」；「发送测试通知」；HyperOS 设置指引入口；退出登录。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    vm: AppViewModel,
    onBack: (() -> Unit)? = null,
    onOpenHyperOs: () -> Unit
) {
    val prefs by vm.prefs.collectAsStateWithLifecycle()
    val connState by vm.connState.collectAsStateWithLifecycle()
    val lastFrameAt by vm.lastFrameAt.collectAsStateWithLifecycle()
    val dndBypassMode by vm.dndBypassMode.collectAsStateWithLifecycle()
    var showLogoutConfirm by remember { mutableStateOf(false) }

    val context = LocalContext.current
    var notifEnabled by remember { mutableStateOf(false) }
    var dndGranted by remember { mutableStateOf(false) }
    var batteryIgnoring by remember { mutableStateOf(false) }

    fun refreshSystemSettings() {
        notifEnabled = SystemSettings.areNotificationsEnabled(context)
        dndGranted = SystemSettings.isNotificationPolicyAccessGranted(context)
        batteryIgnoring = SystemSettings.isIgnoringBatteryOptimizations(context)
    }

    // 从系统设置页返回时刷新状态（ON_RESUME，纯副作用）；已授权则按当前模式重新应用放行规则
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
        refreshSystemSettings()
        if (dndGranted) {
            NotificationHelper.applyDndBypass(context, dndBypassMode)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("设置") },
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
                .padding(horizontal = 16.dp, vertical = 8.dp)
        ) {
            SectionTitle("账户")
            InfoRow(label = "服务器", value = prefs.serverUrl)
            InfoRow(label = "账号", value = prefs.username)
            InfoRow(label = "设备", value = prefs.deviceName)

            SectionTitle("连接")
            InfoRow(label = "连接状态", value = connStateText(connState), valueColor = connStateColor(connState))
            InfoRow(label = "最后收帧", value = formatMillisLocal(lastFrameAt, "HH:mm:ss"))

            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(text = "保持后台连接", style = MaterialTheme.typography.bodyLarge)
                    Text(
                        text = "关闭后停止常驻通知与实时连接，仅手动刷新时拉取消息",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Switch(
                    checked = prefs.keepAlive,
                    onCheckedChange = { vm.setKeepAlive(it) }
                )
            }

            Spacer(Modifier.height(8.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Button(
                    onClick = { vm.reconnect() },
                    modifier = Modifier.weight(1f)
                ) {
                    Text("重新连接")
                }
                OutlinedButton(
                    onClick = { vm.sendTestNotification() },
                    modifier = Modifier.weight(1f)
                ) {
                    Text("发送测试通知")
                }
            }
            Spacer(Modifier.height(6.dp))
            Text(
                text = "「发送测试通知」只在本机发一条演示通知，用于验证通知栏展示与「复制验证码」按钮。",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            QuietHoursSection(vm)

            DndBypassSection(
                vm = vm,
                notifEnabled = notifEnabled,
                dndGranted = dndGranted,
                onOpenPolicyAccess = { SystemSettings.openNotificationPolicyAccessSettings(context) }
            )

            SystemSettingsSection(
                notifEnabled = notifEnabled,
                batteryIgnoring = batteryIgnoring,
                onOpenNotificationSettings = { SystemSettings.openAppNotificationSettings(context) },
                onOpenUrgentChannel = { SystemSettings.openUrgentChannelSettings(context) },
                onRequestIgnoreBattery = { SystemSettings.requestIgnoreBatteryOptimizations(context) }
            )

            SectionTitle("后台保活")
            OutlinedButton(
                onClick = onOpenHyperOs,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("HyperOS 设置指引")
            }
            Spacer(Modifier.height(6.dp))
            Text(
                text = "小米 / 红米手机需要把本应用加入自启动、省电无限制、锁定后台，才能长期稳定收通知。",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            SectionTitle("其它")
            OutlinedButton(
                onClick = { showLogoutConfirm = true },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("退出登录", color = MaterialTheme.colorScheme.error)
            }
            Spacer(Modifier.height(32.dp))
        }
    }

    if (showLogoutConfirm) {
        AlertDialog(
            onDismissRequest = { showLogoutConfirm = false },
            title = { Text("退出登录") },
            text = { Text("将清除本机登录信息、本地消息缓存并停止后台连接。") },
            confirmButton = {
                TextButton(onClick = {
                    showLogoutConfirm = false
                    vm.logout()
                }) {
                    Text("退出", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { showLogoutConfirm = false }) {
                    Text("取消")
                }
            }
        )
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(top = 20.dp, bottom = 8.dp)
    )
}

@Composable
private fun InfoRow(label: String, value: String, valueColor: Color = Color.Unspecified) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.width(84.dp)
        )
        Text(
            text = value.ifEmpty { "—" },
            style = MaterialTheme.typography.bodyMedium,
            color = if (valueColor == Color.Unspecified) MaterialTheme.colorScheme.onSurface else valueColor,
            modifier = Modifier.weight(1f)
        )
    }
}

@Composable
private fun QuietHoursSection(vm: AppViewModel) {
    val state by vm.quietHours.collectAsStateWithLifecycle()
    val context = LocalContext.current

    LaunchedEffect(Unit) { vm.loadSettings() }
    LaunchedEffect(state.saved) {
        if (state.saved) {
            Toast.makeText(context, "已保存", Toast.LENGTH_SHORT).show()
            vm.clearQuietHoursSaved()
        }
    }

    SectionTitle("免打扰时段")

    when {
        state.loading && state.loadError == null -> {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                Spacer(Modifier.width(8.dp))
                Text(
                    "正在加载设置…",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
        state.loadError != null -> {
            val loadError = state.loadError ?: ""
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = loadError,
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.weight(1f)
                )
                TextButton(onClick = { vm.loadSettings() }) { Text("重试") }
            }
        }
        else -> {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("启用免打扰", style = MaterialTheme.typography.bodyLarge)
                    Text(
                        "安静时段内普通推送延后到结束时刻统一提醒；紧急（urgent）通知例外、立即送达。",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Switch(
                    checked = state.enabled,
                    onCheckedChange = { vm.updateQuietHours(enabled = it) }
                )
            }

            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                OutlinedTextField(
                    value = state.start,
                    onValueChange = { vm.updateQuietHours(start = it) },
                    label = { Text("开始") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    placeholder = { Text("23:00") },
                    modifier = Modifier.weight(1f)
                )
                OutlinedTextField(
                    value = state.end,
                    onValueChange = { vm.updateQuietHours(end = it) },
                    label = { Text("结束") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    placeholder = { Text("09:30") },
                    modifier = Modifier.weight(1f)
                )
            }

            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = state.timezone,
                onValueChange = { vm.updateQuietHours(timezone = it) },
                label = { Text("时区") },
                singleLine = true,
                placeholder = { Text("Asia/Shanghai") },
                supportingText = { Text("IANA 时区名，如 Asia/Shanghai") },
                modifier = Modifier.fillMaxWidth()
            )

            val saveError = state.saveError
            if (!saveError.isNullOrBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(
                    saveError,
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall
                )
            }

            Spacer(Modifier.height(12.dp))
            Button(onClick = { vm.saveQuietHours() }, enabled = !state.saving) {
                Text(if (state.saving) "保存中…" else "保存")
            }
        }
    }
}

@Composable
private fun DndBypassSection(
    vm: AppViewModel,
    notifEnabled: Boolean,
    dndGranted: Boolean,
    onOpenPolicyAccess: () -> Unit
) {
    val mode by vm.dndBypassMode.collectAsStateWithLifecycle()

    SectionTitle("系统勿扰放行")

    SettingEntryRow(
        title = "系统勿扰豁免权限",
        state = SystemSettingsLabels.dndLabel(dndGranted),
        hint = "开启后，夜间系统勿扰模式下本应用可按下方范围弹出通知",
        actionLabel = "去开启",
        onClick = onOpenPolicyAccess
    )

    Spacer(Modifier.height(4.dp))
    val candidates = listOf(DndBypass.MODE_URGENT, DndBypass.MODE_HIGH, DndBypass.MODE_ALL)
    candidates.forEach { candidate ->
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable { vm.setDndBypassMode(candidate) }
                .padding(vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            RadioButton(
                selected = mode == candidate,
                onClick = { vm.setDndBypassMode(candidate) }
            )
            Spacer(Modifier.width(8.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = DndBypass.modeLabel(candidate),
                    style = MaterialTheme.typography.bodyLarge
                )
                Text(
                    text = DndBypass.modeHint(candidate),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }

    if (!dndGranted || !notifEnabled) {
        val reason = when {
            !dndGranted && !notifEnabled -> "请先开启系统勿扰豁免权限与通知权限"
            !dndGranted -> "请先开启系统勿扰豁免权限"
            else -> "请先开启通知权限"
        }
        Spacer(Modifier.height(4.dp))
        Text(
            text = "已选择，但尚未生效：$reason",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.error
        )
    }
}

@Composable
private fun SystemSettingsSection(
    notifEnabled: Boolean,
    batteryIgnoring: Boolean,
    onOpenNotificationSettings: () -> Unit,
    onOpenUrgentChannel: () -> Unit,
    onRequestIgnoreBattery: () -> Unit
) {
    SectionTitle("系统设置与通知渠道")

    SettingEntryRow(
        title = "通知权限",
        state = SystemSettingsLabels.notificationLabel(notifEnabled),
        hint = "关闭后本应用不会在通知栏弹出消息",
        actionLabel = "去设置",
        onClick = onOpenNotificationSettings
    )
    SettingEntryRow(
        title = "紧急通知渠道",
        state = null,
        hint = "查看「紧急通知」渠道的提示方式、锁屏与绕过勿扰设置",
        actionLabel = "去渠道",
        onClick = onOpenUrgentChannel
    )
    SettingEntryRow(
        title = "电池优化",
        state = SystemSettingsLabels.batteryLabel(batteryIgnoring),
        hint = "受限后系统可能休眠本应用的后台连接，导致收消息延迟",
        actionLabel = "去设置",
        onClick = onRequestIgnoreBattery
    )
}

@Composable
private fun SettingEntryRow(
    title: String,
    state: String?,
    hint: String?,
    actionLabel: String,
    onClick: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(text = title, style = MaterialTheme.typography.bodyLarge)
            if (!hint.isNullOrBlank()) {
                Text(
                    text = hint,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (!state.isNullOrBlank()) {
                Text(
                    text = state,
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary
                )
            }
        }
        OutlinedButton(onClick = onClick) {
            Text(actionLabel)
        }
    }
}

private fun connStateText(state: ConnState): String = when (state) {
    ConnState.Connected -> "已连接"
    ConnState.Connecting -> "连接中…"
    is ConnState.Reconnecting -> "重连中（第 ${state.attempt} 次）"
    ConnState.Disconnected -> "已断开"
}

@Composable
private fun connStateColor(state: ConnState): Color = when (state) {
    ConnState.Connected -> Color(0xFF16A34A)
    ConnState.Connecting -> Color(0xFFD97706)
    is ConnState.Reconnecting -> Color(0xFFD97706)
    ConnState.Disconnected -> MaterialTheme.colorScheme.onSurfaceVariant
}
