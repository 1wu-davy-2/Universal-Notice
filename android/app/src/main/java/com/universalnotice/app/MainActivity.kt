package com.universalnotice.app

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.runtime.mutableStateOf
import com.universalnotice.app.ui.AppViewModel
import com.universalnotice.app.ui.UniversalNoticeApp

/**
 * 单 Activity 入口：Compose 根界面。
 * 深链：unotify://message/{id}（intent-filter）与 extra "message_id"（onCreate + onNewIntent 都处理）。
 */
class MainActivity : ComponentActivity() {

    private val viewModel: AppViewModel by viewModels()
    private val pendingMessageId = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleIntent(intent)
        setContent {
            UniversalNoticeApp(
                vm = viewModel,
                pendingMessageId = pendingMessageId.value,
                onPendingConsumed = { pendingMessageId.value = null }
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        if (intent == null) return
        var id: String? = null
        if (intent.action == Intent.ACTION_VIEW) {
            val data = intent.data
            if (data != null && data.scheme == "unotify" && data.host == "message") {
                id = data.lastPathSegment
            }
        }
        if (id.isNullOrBlank()) {
            id = intent.getStringExtra(EXTRA_MESSAGE_ID)
        }
        if (!id.isNullOrBlank()) {
            pendingMessageId.value = id
        }
    }

    companion object {
        const val EXTRA_MESSAGE_ID = "message_id"
    }
}
