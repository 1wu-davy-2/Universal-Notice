package com.universalnotice.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.universalnotice.app.R

/**
 * 登录页：服务器地址 +「密码登录 / 配对码」两个 Tab + 测试连接 + 提交。
 * 成功后 ViewModel 保存设置、启动保活服务；根 Composable 自动切换到收件箱（并申请通知权限）。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LoginScreen(vm: AppViewModel) {
    val loginState by vm.loginState.collectAsStateWithLifecycle()
    var serverUrl by rememberSaveable { mutableStateOf(vm.savedServerUrl()) }
    var tab by rememberSaveable { mutableStateOf(0) }
    var username by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    var pairCode by rememberSaveable { mutableStateOf("") }
    var localError by remember { mutableStateOf<String?>(null) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 24.dp, vertical = 32.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Spacer(Modifier.height(24.dp))
        Box(
            modifier = Modifier
                .size(56.dp)
                .clip(RoundedCornerShape(16.dp))
                .background(Color(0xFFFF6900)),
            contentAlignment = Alignment.Center
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_stat_notice),
                contentDescription = null,
                tint = Color.White,
                modifier = Modifier.size(36.dp)
            )
        }
        Spacer(Modifier.height(8.dp))
        Text(
            text = "万能通知",
            style = MaterialTheme.typography.headlineMedium,
            fontWeight = FontWeight.Bold
        )
        Text(
            text = "自建通知推送 · 手机端",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(Modifier.height(24.dp))

        OutlinedTextField(
            value = serverUrl,
            onValueChange = {
                serverUrl = it
                localError = null
            },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("服务器地址") },
            placeholder = { Text("https://notice.example.com") },
            singleLine = true,
            enabled = !loginState.loading,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Done)
        )
        Spacer(Modifier.height(8.dp))
        OutlinedButton(
            onClick = {
                localError = null
                vm.testConnection(serverUrl)
            },
            enabled = !loginState.loading,
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("测试连接")
        }

        Spacer(Modifier.height(16.dp))
        TabRow(selectedTabIndex = tab) {
            Tab(
                selected = tab == 0,
                onClick = {
                    tab = 0
                    localError = null
                },
                text = { Text("密码登录") }
            )
            Tab(
                selected = tab == 1,
                onClick = {
                    tab = 1
                    localError = null
                },
                text = { Text("配对码") }
            )
        }
        Spacer(Modifier.height(16.dp))

        if (tab == 0) {
            OutlinedTextField(
                value = username,
                onValueChange = {
                    username = it
                    localError = null
                },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("用户名") },
                singleLine = true,
                enabled = !loginState.loading
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = password,
                onValueChange = {
                    password = it
                    localError = null
                },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("密码") },
                singleLine = true,
                enabled = !loginState.loading,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done)
            )
            Spacer(Modifier.height(16.dp))
            Button(
                onClick = {
                    localError = null
                    vm.login(serverUrl, username, password)
                },
                enabled = !loginState.loading,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (loginState.loading) "请稍候…" else "登录")
            }
        } else {
            OutlinedTextField(
                value = pairCode,
                onValueChange = { input ->
                    pairCode = input.filter { it.isDigit() }.take(6)
                    localError = null
                },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("6 位配对码") },
                placeholder = { Text("在网页控制台生成") },
                singleLine = true,
                enabled = !loginState.loading,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done)
            )
            Spacer(Modifier.height(16.dp))
            Button(
                onClick = {
                    localError = null
                    vm.pair(serverUrl, pairCode)
                },
                enabled = !loginState.loading,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (loginState.loading) "请稍候…" else "配对登录")
            }
        }

        val err = localError ?: loginState.error
        if (!err.isNullOrBlank()) {
            Spacer(Modifier.height(12.dp))
            Text(
                text = err,
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodyMedium,
                textAlign = TextAlign.Center
            )
        }
        val info = loginState.info
        if (!info.isNullOrBlank()) {
            Spacer(Modifier.height(12.dp))
            Text(
                text = info,
                color = MaterialTheme.colorScheme.primary,
                style = MaterialTheme.typography.bodyMedium,
                textAlign = TextAlign.Center
            )
        }

        Spacer(Modifier.height(20.dp))
        Text(
            text = "提示：登录后请在系统弹窗中允许通知权限；长期后台收消息需按「设置 → HyperOS 设置指引」完成保活设置。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center
        )
    }
}
