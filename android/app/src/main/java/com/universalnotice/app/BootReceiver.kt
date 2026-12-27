package com.universalnotice.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.universalnotice.app.service.NoticeService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * 开机自启：BOOT_COMPLETED → 若已登录且开启 keep_alive → 启动 NoticeService。
 * 整体 try/catch：Android 15+ 对 BOOT_COMPLETED 启动 dataSync 前台服务有限制，失败时静默。
 */
class BootReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        val appContext = context.applicationContext
        var pending: PendingResult? = null
        try {
            pending = goAsync()
            val result = pending
            CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
                try {
                    val app = appContext as? UnApp
                    val prefs = app?.container?.repository?.prefs()
                    if (prefs != null && prefs.token.isNotEmpty() && prefs.keepAlive && prefs.serverUrl.isNotEmpty()) {
                        NoticeService.start(appContext)
                    }
                } catch (e: Exception) {
                    Log.w(TAG, "boot start failed: ${e.message}")
                } finally {
                    try {
                        result.finish()
                    } catch (_: Exception) {
                    }
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "onReceive failed: ${e.message}")
            try {
                pending?.finish()
            } catch (_: Exception) {
            }
        }
    }

    companion object {
        private const val TAG = "BootReceiver"
    }
}
