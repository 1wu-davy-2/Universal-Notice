package com.universalnotice.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.universalnotice.app.service.NoticeService

private const val ROUTE_INBOX = "inbox"
private const val ROUTE_GUIDE = "guide"
private const val ROUTE_SETTINGS = "settings"
private const val ROUTE_DETAIL = "detail/{id}"

/**
 * 根 Composable：未就绪 → 加载圈；未登录 → LoginScreen；
 * 已登录 → 带底部导航栏的 NavHost（收件箱 / 指引 / 设置），详情页不显示底栏。
 */
@Composable
fun UniversalNoticeApp(
    vm: AppViewModel,
    pendingMessageId: String?,
    onPendingConsumed: () -> Unit
) {
    UniversalNoticeTheme {
        val ready by vm.ready.collectAsStateWithLifecycle()
        val prefs by vm.prefs.collectAsStateWithLifecycle()
        Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            when {
                !ready -> Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator()
                }
                !prefs.loggedIn -> LoginScreen(vm = vm)
                else -> LoggedInNavHost(vm = vm, pendingMessageId = pendingMessageId, onPendingConsumed = onPendingConsumed)
            }
        }
    }
}

@Composable
private fun LoggedInNavHost(
    vm: AppViewModel,
    pendingMessageId: String?,
    onPendingConsumed: () -> Unit
) {
    val navController = rememberNavController()
    val context = LocalContext.current
    val prefs by vm.prefs.collectAsStateWithLifecycle()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentRoute = backStackEntry?.destination?.route
    val showBottomBar = currentRoute != ROUTE_DETAIL

    // Android 13+ 通知权限：登录后未授权时申请
    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { _ -> }
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }

    // 保持后台连接：登录后 / 回到前台时确保服务在跑；关闭开关时停止
    LaunchedEffect(prefs.keepAlive, prefs.token) {
        if (prefs.token.isNotEmpty() && prefs.keepAlive) {
            NoticeService.start(context)
        } else if (prefs.token.isEmpty()) {
            NoticeService.stop(context)
        }
    }

    // 深链 unotify://message/{id} 或 extra message_id：跳到详情页
    LaunchedEffect(pendingMessageId, prefs.token) {
        val id = pendingMessageId
        if (!id.isNullOrBlank() && prefs.token.isNotEmpty()) {
            navController.navigate("detail/$id")
            onPendingConsumed()
        }
    }

    Scaffold(
        bottomBar = {
            if (showBottomBar) {
                AppBottomBar(
                    currentRoute = currentRoute,
                    onNavigate = { route ->
                        navController.navigate(route) {
                            launchSingleTop = true
                            restoreState = true
                            popUpTo(ROUTE_INBOX) { saveState = true }
                        }
                    }
                )
            }
        }
    ) { innerPadding ->
        NavHost(
            navController = navController,
            startDestination = ROUTE_INBOX,
            modifier = Modifier.padding(innerPadding)
        ) {
            composable(route = ROUTE_INBOX) {
                InboxScreen(
                    vm = vm,
                    onOpenMessage = { id -> navController.navigate("detail/$id") }
                )
            }
            composable(route = ROUTE_GUIDE) {
                HyperOsGuideScreen()
            }
            composable(
                route = ROUTE_DETAIL,
                arguments = listOf(navArgument("id") { type = NavType.StringType })
            ) { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                DetailScreen(vm = vm, messageId = id, onBack = { navController.popBackStack() })
            }
            composable(route = ROUTE_SETTINGS) {
                SettingsScreen(
                    vm = vm,
                    onBack = null,
                    onOpenHyperOs = { navController.navigate(ROUTE_GUIDE) }
                )
            }
        }
    }
}

@Composable
private fun AppBottomBar(
    currentRoute: String?,
    onNavigate: (String) -> Unit
) {
    NavigationBar {
        NavigationBarItem(
            selected = currentRoute == ROUTE_INBOX,
            onClick = { onNavigate(ROUTE_INBOX) },
            icon = { Icon(Icons.Filled.Notifications, contentDescription = null) },
            label = { Text("收件箱") }
        )
        NavigationBarItem(
            selected = currentRoute == ROUTE_GUIDE,
            onClick = { onNavigate(ROUTE_GUIDE) },
            icon = { Icon(Icons.Filled.Info, contentDescription = null) },
            label = { Text("指引") }
        )
        NavigationBarItem(
            selected = currentRoute == ROUTE_SETTINGS,
            onClick = { onNavigate(ROUTE_SETTINGS) },
            icon = { Icon(Icons.Filled.Settings, contentDescription = null) },
            label = { Text("设置") }
        )
    }
}
