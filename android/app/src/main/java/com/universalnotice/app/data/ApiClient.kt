package com.universalnotice.app.data

import com.universalnotice.app.util.normalizeServerUrl
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** 统一 API 异常：code 为契约错误码（或 network_error/bad_url/http_xxx），httpStatus 为 HTTP 状态码（网络错误为 0）。 */
class ApiException(
    val code: String,
    message: String,
    val httpStatus: Int = 0
) : Exception(message)

/**
 * REST 客户端：OkHttp + kotlinx.serialization，全部 suspend + Dispatchers.IO + call.execute()。
 * server_url / token 通过 provider 实时读取（由 Repository 的 RuntimeCache 提供）。
 */
class ApiClient(
    private val baseUrlProvider: () -> String,
    private val tokenProvider: () -> String?
) {

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .build()

    // ------------------------------------------------------------ 系统

    suspend fun healthz(serverUrl: String): HealthDto {
        val text = request("GET", "/healthz", auth = false, baseOverride = serverUrl)
        return AppJson.decodeFromString(HealthDto.serializer(), text)
    }

    // ------------------------------------------------------------ 认证

    suspend fun login(serverUrl: String, username: String, password: String): TokenResponse {
        val body = AppJson.encodeToString(LoginRequest.serializer(), LoginRequest(username = username, password = password))
        val text = request("POST", "/api/v1/auth/login", body = body, auth = false, baseOverride = serverUrl)
        return AppJson.decodeFromString(TokenResponse.serializer(), text)
    }

    suspend fun pair(serverUrl: String, code: String, deviceName: String): TokenResponse {
        val body = AppJson.encodeToString(
            PairRequest.serializer(),
            PairRequest(code = code, deviceName = deviceName.ifEmpty { null })
        )
        val text = request("POST", "/api/v1/auth/pair", body = body, auth = false, baseOverride = serverUrl)
        return AppJson.decodeFromString(TokenResponse.serializer(), text)
    }

    suspend fun me(): MeDto {
        val text = request("GET", "/api/v1/auth/me")
        return AppJson.decodeFromString(MeDto.serializer(), text)
    }

    suspend fun logout() {
        request("POST", "/api/v1/auth/logout")
    }

    // ------------------------------------------------------------ 消息

    suspend fun messages(
        limit: Int? = null,
        beforeSeq: Long? = null,
        afterSeq: Long? = null,
        sourceId: Long? = null,
        unread: Boolean? = null,
        q: String? = null
    ): MessageListDto {
        val query = LinkedHashMap<String, String?>()
        if (limit != null) query["limit"] = limit.toString()
        if (beforeSeq != null) query["before_seq"] = beforeSeq.toString()
        if (afterSeq != null) query["after_seq"] = afterSeq.toString()
        if (sourceId != null) query["source_id"] = sourceId.toString()
        if (unread != null) query["unread"] = if (unread) "1" else "0"
        if (!q.isNullOrEmpty()) query["q"] = q
        val text = request("GET", "/api/v1/messages", query = query)
        return AppJson.decodeFromString(MessageListDto.serializer(), text)
    }

    suspend fun getMessage(id: String): MessageDto {
        val text = request("GET", "/api/v1/messages/$id")
        return AppJson.decodeFromString(MessageDto.serializer(), text)
    }

    suspend fun markRead(id: String): ReadStateDto {
        val text = request("POST", "/api/v1/messages/$id/read")
        return AppJson.decodeFromString(ReadStateDto.serializer(), text)
    }

    suspend fun markUnread(id: String): ReadStateDto {
        val text = request("POST", "/api/v1/messages/$id/unread")
        return AppJson.decodeFromString(ReadStateDto.serializer(), text)
    }

    suspend fun readAll(sourceId: Long? = null): ReadAllResponse {
        val body = AppJson.encodeToString(ReadAllRequest.serializer(), ReadAllRequest(sourceId = sourceId))
        val text = request("POST", "/api/v1/messages/read-all", body = body)
        return AppJson.decodeFromString(ReadAllResponse.serializer(), text)
    }

    suspend fun deleteMessage(id: String) {
        request("DELETE", "/api/v1/messages/$id")
    }

    // ------------------------------------------------------------ 来源

    suspend fun sources(): SourceListDto {
        val text = request("GET", "/api/v1/sources")
        return AppJson.decodeFromString(SourceListDto.serializer(), text)
    }

    // ------------------------------------------------------------ 设置（免打扰时段）

    /** GET /api/v1/settings：拉取免打扰时段等设置。 */
    suspend fun getSettings(): SettingsDto {
        val text = request("GET", "/api/v1/settings")
        return AppJson.decodeFromString(SettingsDto.serializer(), text)
    }

    /** PATCH /api/v1/settings：仅提交 quiet_hours 子集，返回服务端完整对象。 */
    suspend fun patchSettings(patch: SettingsPatchRequest): SettingsDto {
        val body = AppJson.encodeToString(SettingsPatchRequest.serializer(), patch)
        val text = request("PATCH", "/api/v1/settings", body = body)
        return AppJson.decodeFromString(SettingsDto.serializer(), text)
    }

    // ------------------------------------------------------------ 底层请求

    private suspend fun request(
        method: String,
        path: String,
        body: String? = null,
        query: Map<String, String?> = emptyMap(),
        auth: Boolean = true,
        baseOverride: String? = null
    ): String = withContext(Dispatchers.IO) {
        val base = normalizeServerUrl(baseOverride ?: baseUrlProvider())
        if (base.isEmpty()) throw ApiException("bad_url", "未设置服务器地址", 0)
        val url = (base + path).toHttpUrlOrNull()
            ?.newBuilder()
            ?.apply {
                query.forEach { (k, v) ->
                    if (v != null) addQueryParameter(k, v)
                }
            }
            ?.build()
            ?: throw ApiException("bad_url", "服务器地址无效：$base", 0)

        val builder = Request.Builder().url(url).header("Accept", "application/json")
        if (auth) {
            val token = tokenProvider()
            if (token.isNullOrEmpty()) throw ApiException("unauthorized", "尚未登录", 401)
            builder.header("Authorization", "Bearer $token")
        }
        when (method) {
            "POST" -> builder.post((body ?: "{}").toRequestBody(JSON_MEDIA))
            "PATCH" -> builder.patch((body ?: "{}").toRequestBody(JSON_MEDIA))
            "PUT" -> builder.put((body ?: "{}").toRequestBody(JSON_MEDIA))
            "DELETE" -> builder.delete()
            else -> builder.get()
        }

        try {
            client.newCall(builder.build()).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw toApiException(resp.code, text)
                }
                text
            }
        } catch (e: ApiException) {
            throw e
        } catch (e: IOException) {
            throw ApiException("network_error", "无法连接服务器：${e.message ?: "网络错误"}", 0)
        } catch (e: IllegalArgumentException) {
            throw ApiException("bad_url", "服务器地址无效：$base", 0)
        }
    }

    private fun toApiException(httpCode: Int, responseText: String): ApiException {
        var errCode = "http_$httpCode"
        var errMsg = when (httpCode) {
            400 -> "请求参数有误"
            401 -> "未授权或登录已失效"
            403 -> "没有权限"
            404 -> "资源不存在"
            409 -> "资源冲突"
            413 -> "内容过大"
            422 -> "参数校验失败"
            429 -> "请求过于频繁，请稍后再试"
            else -> "请求失败（HTTP $httpCode）"
        }
        try {
            val detail = AppJson.decodeFromString(ApiErrorBody.serializer(), responseText).error
            if (detail != null) {
                if (detail.code.isNotEmpty()) errCode = detail.code
                if (detail.message.isNotEmpty()) errMsg = detail.message
            }
        } catch (_: Exception) {
            // 响应体不是契约错误格式，保留默认提示
        }
        return ApiException(errCode, errMsg, httpCode)
    }

    companion object {
        private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()
    }
}
