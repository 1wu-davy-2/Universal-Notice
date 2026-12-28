package com.universalnotice.app.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement

/**
 * 全局 JSON 配置：对齐接口契约（contracts/openapi.json / docs/02 §3.5）。
 * 所有 DTO 字段用 @SerialName 对齐 snake_case；带默认值以容忍服务端新增字段。
 */
val AppJson: Json = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    coerceInputValues = true
    encodeDefaults = true
    isLenient = true
}

// ---------------------------------------------------------------- 通用错误

@Serializable
data class ApiErrorDetail(
    val code: String = "internal_error",
    val message: String = ""
)

@Serializable
data class ApiErrorBody(
    val error: ApiErrorDetail? = null
)

@Serializable
data class HealthDto(
    val status: String = "",
    val version: String = "",
    val time: String = ""
)

// ---------------------------------------------------------------- 认证

@Serializable
data class UserDto(
    val id: Long = 0,
    val username: String = ""
)

@Serializable
data class LoginRequest(
    val username: String,
    val password: String
)

@Serializable
data class PairRequest(
    val code: String,
    @SerialName("device_name") val deviceName: String? = null
)

@Serializable
data class TokenResponse(
    val token: String = "",
    val user: UserDto = UserDto()
)

@Serializable
data class MeDto(
    val id: Long = 0,
    val username: String = "",
    @SerialName("server_version") val serverVersion: String = "",
    @SerialName("ws_path") val wsPath: String = "/api/v1/ws"
)

@Serializable
data class PairingCodeDto(
    val code: String = "",
    @SerialName("expires_at") val expiresAt: String = ""
)

// ---------------------------------------------------------------- 来源

@Serializable
data class SourceDto(
    val id: Long = 0,
    val slug: String = "",
    val name: String = "",
    val icon: String = "📣",
    val color: String = "#3B82F6",
    @SerialName("icon_svg") val iconSvg: String? = null,
    @SerialName("default_priority") val defaultPriority: Int = 3,
    val enabled: Boolean = true,
    @SerialName("token_prefix") val tokenPrefix: String = "",
    @SerialName("created_at") val createdAt: String = ""
)

@Serializable
data class SourceListDto(
    val items: List<SourceDto> = emptyList()
)

// ---------------------------------------------------------------- 消息

@Serializable
data class MessageSourceDto(
    val id: Long = 0,
    val slug: String = "",
    val name: String = "",
    val icon: String = "📣",
    val color: String = "#3B82F6",
    @SerialName("icon_svg") val iconSvg: String? = null
)

@Serializable
data class ActionDto(
    val type: String = "copy",
    val label: String = "",
    val value: String = ""
)

@Serializable
data class MessageDto(
    val id: String = "",
    val seq: Long = 0,
    val source: MessageSourceDto? = null,
    val title: String = "",
    val body: String = "",
    val format: String = "text",
    val priority: Int = 3,
    val tags: List<String> = emptyList(),
    val actions: List<ActionDto> = emptyList(),
    @SerialName("click_url") val clickUrl: String? = null,
    val code: String? = null,
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("updated_at") val updatedAt: String = "",
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("read_at") val readAt: String? = null,
    @SerialName("notify_at") val notifyAt: String? = null,
    @SerialName("notified_at") val notifiedAt: String? = null
)

@Serializable
data class MessageListDto(
    val items: List<MessageDto> = emptyList(),
    @SerialName("has_more") val hasMore: Boolean = false,
    @SerialName("latest_seq") val latestSeq: Long = 0
)

@Serializable
data class ReadStateDto(
    val id: String = "",
    @SerialName("read_at") val readAt: String? = null
)

@Serializable
data class ReadAllRequest(
    @SerialName("source_id") val sourceId: Long? = null
)

@Serializable
data class ReadAllResponse(
    val updated: Int = 0
)

// ---------------------------------------------------------------- 设置（免打扰时段）

/** 免打扰时段（GET /api/v1/settings 响应 / PATCH 回填）。 */
@Serializable
data class QuietHoursDto(
    val enabled: Boolean = false,
    val start: String = "23:00",
    val end: String = "09:30",
    val timezone: String = "Asia/Shanghai"
)

@Serializable
data class SettingsDto(
    @SerialName("quiet_hours") val quietHours: QuietHoursDto = QuietHoursDto()
)

/** PATCH /api/v1/settings 的 quiet_hours 子集字段（null = 不发送该字段）。 */
@Serializable
data class QuietHoursPatch(
    val enabled: Boolean? = null,
    val start: String? = null,
    val end: String? = null,
    val timezone: String? = null
)

@Serializable
data class SettingsPatchRequest(
    @SerialName("quiet_hours") val quietHours: QuietHoursPatch
)

// ---------------------------------------------------------------- WebSocket 帧

/**
 * 服务端 → 客户端的统一信封：`{ "type": ..., "data": ... }`。
 * `hello` 帧的字段在顶层（server_version / latest_seq / ping_interval），单独解码。
 */
@Serializable
data class WsFrame(
    val type: String = "",
    val data: JsonElement? = null
)

@Serializable
data class WsHelloData(
    @SerialName("server_version") val serverVersion: String = "",
    @SerialName("latest_seq") val latestSeq: Long = 0,
    @SerialName("ping_interval") val pingInterval: Int = 25
)

@Serializable
data class WsDeleteData(
    val id: String = "",
    val seq: Long = 0
)

@Serializable
data class WsSyncCompleteData(
    @SerialName("latest_seq") val latestSeq: Long = 0
)

@Serializable
data class WsErrorData(
    val code: String = "",
    val message: String = ""
)
