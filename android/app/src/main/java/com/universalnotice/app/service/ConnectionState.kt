package com.universalnotice.app.service

import kotlinx.coroutines.flow.MutableStateFlow

/** WebSocket 连接状态。 */
sealed class ConnState {
    object Disconnected : ConnState()
    object Connecting : ConnState()
    object Connected : ConnState()
    data class Reconnecting(val attempt: Int) : ConnState()
}

/**
 * 全局连接状态总线：前台服务写入，UI（收件箱 / 设置页）读取。
 */
object ConnectionStateBus {
    val state: MutableStateFlow<ConnState> = MutableStateFlow<ConnState>(ConnState.Disconnected)

    /** 最近一次收到任意 WS 帧的本地时间（毫秒）；null 表示尚未收到。 */
    val lastFrameAt: MutableStateFlow<Long?> = MutableStateFlow<Long?>(null)
}
