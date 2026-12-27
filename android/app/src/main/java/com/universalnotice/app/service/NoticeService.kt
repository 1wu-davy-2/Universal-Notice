package com.universalnotice.app.service

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.content.ContextCompat
import com.universalnotice.app.UnApp
import com.universalnotice.app.data.ApiException
import com.universalnotice.app.data.AppJson
import com.universalnotice.app.data.MessageDto
import com.universalnotice.app.data.UpsertResult
import com.universalnotice.app.data.WsDeleteData
import com.universalnotice.app.data.WsErrorData
import com.universalnotice.app.data.WsFrame
import com.universalnotice.app.data.WsHelloData
import com.universalnotice.app.data.WsSyncCompleteData
import com.universalnotice.app.notify.NotificationHelper
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.serialization.json.decodeFromJsonElement

/**
 * 常驻前台服务（foregroundServiceType="dataSync"）：
 * - onStartCommand 立即 startForeground（5 秒内），START_STICKY
 * - 连接逻辑在 WsConnection；帧处理在本类 handleFrame（切到 Dispatchers.IO 调 Repository）
 * - hello → 记录 server_version/latest_seq，latest_seq > last_seq 时补拉 after_seq
 * - message / message_update → upsert + 发通知（同一通知 ID），更新 last_seq
 * - message_delete → 删本地 + 取消通知
 * - sync_complete → last_seq = max(last_seq, latest_seq)，并轻量刷新校准本地列表
 */
class NoticeService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val frames = Channel<String>(Channel.UNLIMITED)

    @Volatile
    private var ws: WsConnection? = null
    private var connectJob: Job? = null
    private var processorJob: Job? = null
    private var serverVersion: String = ""

    override fun onCreate() {
        super.onCreate()
        NotificationHelper.ensureChannels(this)
        processorJob = scope.launch {
            for (text in frames) {
                try {
                    handleFrame(text)
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    Log.w(TAG, "handleFrame failed: ${e.message}")
                }
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val action = intent?.action
        if (action == ACTION_STOP) {
            // 通知栏「断开」：先确保前台状态合法再停止
            try {
                startForegroundCompat()
            } catch (_: Exception) {
            }
            stopSelf()
            return START_NOT_STICKY
        }

        try {
            startForegroundCompat()
        } catch (e: Exception) {
            // Android 12+ 后台启动限制 / Android 15 dataSync 限制等：静默失败
            Log.w(TAG, "startForeground failed: ${e.message}")
            stopSelf()
            return START_NOT_STICKY
        }

        if (action == ACTION_RECONNECT) {
            ws?.forceReconnect() ?: connectJob?.cancel()
        }
        ensureConnection()
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        try {
            ws?.stop()
        } catch (_: Exception) {
        }
        ws = null
        connectJob?.cancel()
        processorJob?.cancel()
        scope.cancel()
        frames.close()
        ConnectionStateBus.state.value = ConnState.Disconnected
        super.onDestroy()
    }

    // ------------------------------------------------------------ 前台通知

    private fun startForegroundCompat() {
        val notification = NotificationHelper.buildConnectionNotification(this)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NotificationHelper.CONNECTION_NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
            )
        } else {
            startForeground(NotificationHelper.CONNECTION_NOTIFICATION_ID, notification)
        }
    }

    // ------------------------------------------------------------ 建连

    private fun ensureConnection() {
        if (ws != null || connectJob?.isActive == true) return
        val app = application as? UnApp ?: return
        val repository = app.container.repository
        connectJob = scope.launch {
            val prefs = try {
                repository.prefs()
            } catch (e: Exception) {
                Log.w(TAG, "read prefs failed: ${e.message}")
                null
            }
            if (prefs == null || prefs.token.isEmpty() || prefs.serverUrl.isEmpty()) {
                ConnectionStateBus.state.value = ConnState.Disconnected
                stopSelf()
                return@launch
            }
            val connection = WsConnection(
                scope = scope,
                context = applicationContext,
                serverUrl = prefs.serverUrl,
                token = prefs.token,
                lastSeqProvider = { repository.lastSeqCached() },
                onText = { text -> frames.trySend(text) },
                onUnauthorized = {
                    // 4401：token 无效/被停用。清除本地会话（DataStore + Room）后停服务，
                    // 由 ViewModel 观察 prefs 流回到登录页；不再循环重连。
                    Log.w(TAG, "websocket unauthorized, clearing session and stopping service")
                    scope.launch {
                        try {
                            repository.logout()
                        } catch (e: Exception) {
                            Log.w(TAG, "unauthorized logout failed: ${e.message}")
                        }
                        stopSelf()
                    }
                }
            )
            ws = connection
            connection.start()
        }
    }

    // ------------------------------------------------------------ 帧处理

    private suspend fun handleFrame(text: String) {
        val app = application as? UnApp ?: return
        val repository = app.container.repository

        val root = try {
            AppJson.parseToJsonElement(text)
        } catch (_: Exception) {
            return
        }
        val frame = try {
            AppJson.decodeFromJsonElement(WsFrame.serializer(), root)
        } catch (_: Exception) {
            return
        }

        when (frame.type) {
            "hello" -> {
                val hello = try {
                    AppJson.decodeFromJsonElement(WsHelloData.serializer(), root)
                } catch (_: Exception) {
                    WsHelloData()
                }
                serverVersion = hello.serverVersion
                val lastSeq = repository.lastSeq()
                if (hello.latestSeq > lastSeq) {
                    try {
                        repository.backfill(lastSeq) { dto ->
                            NotificationHelper.showMessage(this, dto, reAlert = false)
                        }
                    } catch (e: ApiException) {
                        Log.w(TAG, "backfill failed: ${e.code} ${e.message}")
                    }
                }
            }

            "message", "message_update" -> {
                val data = frame.data ?: return
                val dto = try {
                    AppJson.decodeFromJsonElement(MessageDto.serializer(), data)
                } catch (_: Exception) {
                    return
                }
                val result = repository.upsertFromServer(dto)
                if (result != UpsertResult.UNCHANGED) {
                    val reAlert = frame.type == "message_update" || result == UpsertResult.UPDATED
                    NotificationHelper.showMessage(this, dto, reAlert = reAlert)
                }
                repository.bumpLastSeq(dto.seq)
            }

            "message_delete" -> {
                val data = frame.data ?: return
                val deleted = try {
                    AppJson.decodeFromJsonElement(WsDeleteData.serializer(), data)
                } catch (_: Exception) {
                    return
                }
                repository.deleteLocal(deleted.id, deleted.seq)
                NotificationHelper.cancel(this, deleted.seq)
            }

            "sync_complete" -> {
                val data = frame.data
                val latest = if (data != null) {
                    try {
                        AppJson.decodeFromJsonElement(WsSyncCompleteData.serializer(), data).latestSeq
                    } catch (_: Exception) {
                        0L
                    }
                } else {
                    0L
                }
                if (latest > 0L) repository.bumpLastSeq(latest)
                // 回放结束：轻量刷新一次校准本地列表（失败忽略）
                try {
                    repository.refreshSilently(30)
                } catch (_: Exception) {
                }
            }

            "error" -> {
                val data = frame.data
                if (data != null) {
                    val err = try {
                        AppJson.decodeFromJsonElement(WsErrorData.serializer(), data)
                    } catch (_: Exception) {
                        WsErrorData()
                    }
                    Log.w(TAG, "server error frame: ${err.code} ${err.message}")
                }
            }

            // pong / ping：lastFrameAt 已在 WsConnection.onMessage 更新，这里无需处理
            else -> {
            }
        }
    }

    companion object {
        private const val TAG = "NoticeService"

        const val ACTION_STOP = "com.universalnotice.app.action.STOP"
        const val ACTION_RECONNECT = "com.universalnotice.app.action.RECONNECT"

        /** 启动（或确保）前台服务。整体 try/catch：后台启动限制时静默失败。 */
        fun start(context: Context) {
            try {
                val intent = Intent(context.applicationContext, NoticeService::class.java)
                ContextCompat.startForegroundService(context.applicationContext, intent)
            } catch (e: Exception) {
                Log.w(TAG, "start failed: ${e.message}")
            }
        }

        fun stop(context: Context) {
            try {
                context.applicationContext.stopService(Intent(context.applicationContext, NoticeService::class.java))
            } catch (e: Exception) {
                Log.w(TAG, "stop failed: ${e.message}")
            }
        }

        /** 「重新连接」：触发服务内 WS 立即重连。 */
        fun reconnect(context: Context) {
            try {
                val intent = Intent(context.applicationContext, NoticeService::class.java)
                    .setAction(ACTION_RECONNECT)
                ContextCompat.startForegroundService(context.applicationContext, intent)
            } catch (e: Exception) {
                Log.w(TAG, "reconnect failed: ${e.message}")
            }
        }
    }
}
