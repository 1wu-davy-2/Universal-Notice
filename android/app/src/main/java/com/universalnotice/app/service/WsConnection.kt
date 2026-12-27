package com.universalnotice.app.service

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.util.Log
import com.universalnotice.app.util.ReconnectPolicy
import com.universalnotice.app.util.buildWsUrl
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.random.Random

/**
 * OkHttp WebSocket 封装：
 * - 连接：wss(s)://host/api/v1/ws?since_seq=<last_seq>，Header Authorization: Bearer <token>
 * - 心跳：每 25s 发 {"type":"ping","t":<ms>}；OkHttp 自身 pingInterval=20s
 * - 看门狗：60s 内没收到任何帧 → cancel 当前连接触发重连
 * - 重连退避：1,2,4,8,16,30,60 秒 + ±20% 抖动；收到任意帧即重置
 * - ConnectivityManager.NetworkCallback：网络恢复 → 立即结束退避并重连
 * 协议帧的 JSON 解码交给 NoticeService（onText 回调）。
 */
class WsConnection(
    private val scope: CoroutineScope,
    context: Context,
    private val serverUrl: String,
    private val token: String,
    private val lastSeqProvider: () -> Long,
    private val onText: (String) -> Unit,
    private val onUnauthorized: () -> Unit
) {
    private val appContext: Context = context.applicationContext

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .build()

    private val wakeUps = Channel<Unit>(Channel.CONFLATED)
    private val lock = Any()

    @Volatile
    private var currentSocket: WebSocket? = null

    @Volatile
    private var stopped = false

    private var loopJob: Job? = null
    private var networkCallback: ConnectivityManager.NetworkCallback? = null

    fun start() {
        if (loopJob != null) return
        registerNetwork()
        loopJob = scope.launch { runLoop() }
    }

    /** 立即重连：取消当前连接（由 runLoop 自然进入重连）或打断退避等待。 */
    fun forceReconnect() {
        val socket = currentSocket
        if (socket != null) {
            try {
                socket.cancel()
            } catch (_: Exception) {
            }
        } else {
            wakeUps.trySend(Unit)
        }
    }

    fun stop() {
        stopped = true
        unregisterNetwork()
        loopJob?.cancel()
        loopJob = null
        val socket = currentSocket
        currentSocket = null
        if (socket != null) {
            try {
                socket.cancel()
            } catch (_: Exception) {
            }
        }
        try {
            client.dispatcher.executorService.shutdown()
        } catch (_: Exception) {
        }
        try {
            client.connectionPool.evictAll()
        } catch (_: Exception) {
        }
        publish(ConnState.Disconnected)
    }

    // ------------------------------------------------------------ 主循环

    private suspend fun runLoop() {
        var attempt = 0
        while (!stopped) {
            if (token.isEmpty()) {
                publish(ConnState.Disconnected)
                delay(2000)
                continue
            }
            publish(if (attempt <= 0) ConnState.Connecting else ConnState.Reconnecting(attempt))

            val url = buildWsUrl(serverUrl, lastSeqProvider())
            val request = try {
                Request.Builder().url(url).header("Authorization", "Bearer $token").build()
            } catch (e: Exception) {
                Log.w(TAG, "bad ws url: $url (${e.message})")
                delay(5000)
                continue
            }

            val opened = CompletableDeferred<Boolean>()
            val closed = CompletableDeferred<Unit>()
            val frameCount = AtomicInteger(0)
            val openedAt = System.currentTimeMillis()
            var unauthorizedFlag = false
            var closeCode = 0

            val listener = object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    synchronized(lock) { currentSocket = webSocket }
                    opened.complete(true)
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    frameCount.incrementAndGet()
                    ConnectionStateBus.lastFrameAt.value = System.currentTimeMillis()
                    publish(ConnState.Connected)
                    try {
                        onText(text)
                    } catch (e: Exception) {
                        Log.w(TAG, "onText failed: ${e.message}")
                    }
                }

                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                    closeCode = code
                    if (code == 4401) unauthorizedFlag = true
                    try {
                        webSocket.close(1000, null)
                    } catch (_: Exception) {
                    }
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    if (code == 4401) unauthorizedFlag = true
                    closed.complete(Unit)
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    Log.w(TAG, "ws failure: ${t.javaClass.simpleName}: ${t.message}")
                    opened.complete(false)
                    closed.complete(Unit)
                }
            }

            var socket: WebSocket? = null
            try {
                socket = client.newWebSocket(request, listener)
            } catch (e: Exception) {
                Log.w(TAG, "newWebSocket failed: ${e.message}")
                opened.complete(false)
                closed.complete(Unit)
            }

            val isOpen = try {
                opened.await()
            } catch (e: Exception) {
                false
            }
            val ws = socket
            if (!isOpen || ws == null) {
                if (unauthorizedFlag || closeCode == 4401) {
                    publish(ConnState.Disconnected)
                    try {
                        onUnauthorized()
                    } catch (_: Exception) {
                    }
                    break
                }
                attempt += 1
                backoff(attempt)
                continue
            }

            // 心跳：每 25s 发应用层 ping
            val heartbeatJob = scope.launch {
                while (isActive) {
                    delay(PING_INTERVAL_MS)
                    try {
                        ws.send("{\"type\":\"ping\",\"t\":${System.currentTimeMillis()}}")
                    } catch (_: Exception) {
                    }
                }
            }
            // 看门狗：60s 内没收到任何帧 → 主动断开
            val watchdogJob = scope.launch {
                while (isActive) {
                    delay(WATCHDOG_TICK_MS)
                    val last = maxOf(openedAt, ConnectionStateBus.lastFrameAt.value ?: 0L)
                    if (System.currentTimeMillis() - last > IDLE_TIMEOUT_MS) {
                        Log.w(TAG, "no frame for ${IDLE_TIMEOUT_MS}ms, cancelling socket")
                        try {
                            ws.cancel()
                        } catch (_: Exception) {
                        }
                        break
                    }
                }
            }

            try {
                closed.await()
            } catch (_: Exception) {
            }
            heartbeatJob.cancel()
            watchdogJob.cancel()
            synchronized(lock) {
                if (currentSocket === ws) currentSocket = null
            }

            if (unauthorizedFlag || closeCode == 4401) {
                publish(ConnState.Disconnected)
                try {
                    onUnauthorized()
                } catch (_: Exception) {
                }
                break
            }

            if (frameCount.get() > 0) attempt = 0
            attempt += 1
            backoff(attempt)
        }
        publish(ConnState.Disconnected)
    }

    /** 退避等待：1,2,4,8,16,30,60s ±20% 抖动；期间网络恢复可被 wakeUps 立即打断。 */
    private suspend fun backoff(attempt: Int) {
        val base = ReconnectPolicy.baseDelayMs(attempt)
        val jittered = ReconnectPolicy.jitterMs(base, Random.nextDouble())
        publish(ConnState.Reconnecting(attempt))
        withTimeoutOrNull(jittered) {
            wakeUps.receive()
        }
    }

    private fun publish(state: ConnState) {
        if (ConnectionStateBus.state.value != state) {
            ConnectionStateBus.state.value = state
        }
    }

    // ------------------------------------------------------------ 网络回调

    private fun registerNetwork() {
        if (networkCallback != null) return
        try {
            val cm = appContext.getSystemService(ConnectivityManager::class.java) ?: return
            val callback = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    val state = ConnectionStateBus.state.value
                    if (state is ConnState.Reconnecting || state == ConnState.Disconnected) {
                        wakeUps.trySend(Unit)
                    }
                }

                override fun onLost(network: Network) {
                    // 断网：让 OkHttp 自己感知失败；失败后会走重连退避，网络恢复时 onAvailable 立即唤醒。
                }
            }
            cm.registerDefaultNetworkCallback(callback)
            networkCallback = callback
        } catch (e: Exception) {
            Log.w(TAG, "registerNetwork failed: ${e.message}")
        }
    }

    private fun unregisterNetwork() {
        val callback = networkCallback ?: return
        networkCallback = null
        try {
            appContext.getSystemService(ConnectivityManager::class.java)?.unregisterNetworkCallback(callback)
        } catch (_: Exception) {
        }
    }

    companion object {
        private const val TAG = "WsConnection"
        private const val PING_INTERVAL_MS = 25_000L
        private const val WATCHDOG_TICK_MS = 10_000L
        private const val IDLE_TIMEOUT_MS = 60_000L
    }
}
