package com.universalnotice.app.data

import android.content.Context
import com.universalnotice.app.util.normalizeServerUrl
import com.universalnotice.app.util.nowIso
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.launch
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer

/** 进程内可同步读取的缓存（供 OkHttp 的同步回调读取 server_url / token / last_seq）。 */
class RuntimeCache {
    @Volatile var serverUrl: String = ""
    @Volatile var token: String? = null
    @Volatile var lastSeq: Long = 0L
}

enum class UpsertResult { NEW, UPDATED, UNCHANGED }

/**
 * 统一数据入口：网络（ApiClient） + 本地库（Room） + 设置（DataStore）协同。
 */
class Repository(
    context: Context,
    val settings: AppSettings,
    private val api: ApiClient,
    db: AppDatabase,
    private val cache: RuntimeCache
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val messageDao = db.messageDao()
    private val sourceDao = db.sourceDao()

    val messages: Flow<List<MessageEntity>> = messageDao.observeAll()
    val sources: Flow<List<SourceEntity>> = sourceDao.observeAll()

    init {
        // DataStore → 内存缓存（登录 / 退出 / lastSeq 变化实时同步）
        scope.launch {
            settings.flow.collect { p ->
                cache.serverUrl = p.serverUrl
                cache.token = p.token.ifEmpty { null }
                cache.lastSeq = p.lastSeq
            }
        }
    }

    // ------------------------------------------------------------ 基础

    suspend fun prefs(): AppPrefs = settings.snapshot()

    fun lastSeqCached(): Long = cache.lastSeq

    suspend fun lastSeq(): Long {
        val persisted = settings.snapshot().lastSeq
        if (persisted > cache.lastSeq) cache.lastSeq = persisted
        return cache.lastSeq
    }

    suspend fun bumpLastSeq(seq: Long) {
        if (seq > cache.lastSeq) {
            cache.lastSeq = seq
            try {
                settings.setLastSeq(seq)
            } catch (_: Exception) {
            }
        }
    }

    // ------------------------------------------------------------ 认证

    suspend fun testConnection(serverUrl: String): HealthDto = api.healthz(serverUrl)

    suspend fun login(serverUrl: String, username: String, password: String, deviceName: String): AppPrefs {
        val base = normalizeServerUrl(serverUrl)
        val resp = api.login(base, username, password)
        return afterLogin(base, resp, deviceName)
    }

    suspend fun pair(serverUrl: String, code: String, deviceName: String): AppPrefs {
        val base = normalizeServerUrl(serverUrl)
        val resp = api.pair(base, code, deviceName)
        return afterLogin(base, resp, deviceName)
    }

    private suspend fun afterLogin(base: String, resp: TokenResponse, deviceName: String): AppPrefs {
        settings.saveLogin(
            serverUrl = base,
            token = resp.token,
            username = resp.user.username,
            keepAlive = true,
            deviceName = deviceName
        )
        cache.serverUrl = base
        cache.token = resp.token
        return prefs()
    }

    /** 退出登录：尽力吊销服务端会话 → 清 DataStore 登录信息 → 清本地缓存库。 */
    suspend fun logout() {
        try {
            api.logout()
        } catch (_: Exception) {
        }
        try {
            settings.clearLogin()
        } catch (_: Exception) {
        }
        cache.token = null
        cache.lastSeq = 0L
        try {
            messageDao.clear()
            sourceDao.clear()
        } catch (_: Exception) {
        }
    }

    // ------------------------------------------------------------ 消息拉取

    /** 首页刷新：GET /messages?limit=30，合并进本地库。 */
    suspend fun refresh(limit: Int = 30): MessageListDto {
        val res = api.messages(limit = limit)
        for (m in res.items) {
            upsertFromServer(m)
        }
        bumpLastSeq(res.latestSeq)
        return res
    }

    suspend fun refreshSilently(limit: Int = 30) {
        if (cache.token == null) return
        try {
            refresh(limit)
        } catch (_: Exception) {
        }
    }

    /** 加载更早的消息：GET /messages?limit=&before_seq=。 */
    suspend fun loadMore(beforeSeq: Long, limit: Int = 30): MessageListDto {
        val res = api.messages(limit = limit, beforeSeq = beforeSeq)
        for (m in res.items) {
            upsertFromServer(m)
        }
        return res
    }

    /** 搜索：GET /messages?q=（只返回匹配项；调用方负责 upsert 与筛选）。 */
    suspend fun search(q: String, limit: Int = 50): MessageListDto =
        api.messages(limit = limit.coerceIn(1, 100), q = q)

    /** 一次补拉（hello 后 latest_seq > last_seq 时调用），按 seq 去重，每页 200。 */
    suspend fun backfill(afterSeq: Long, onMessage: suspend (MessageDto) -> Unit): Int {
        var cursor = afterSeq
        var pages = 0
        var notified = 0
        while (pages < 10) {
            val res = api.messages(limit = 200, afterSeq = cursor)
            if (res.items.isEmpty()) break
            var maxSeq = cursor
            for (m in res.items.sortedBy { it.seq }) {
                if (m.seq <= cursor) continue
                val result = upsertFromServer(m)
                if (m.seq > maxSeq) maxSeq = m.seq
                if (result != UpsertResult.UNCHANGED) {
                    try {
                        onMessage(m)
                    } catch (_: Exception) {
                    }
                    notified++
                }
            }
            pages++
            if (maxSeq <= cursor) break
            cursor = maxSeq
            bumpLastSeq(cursor)
            if (res.items.size < 200) break
        }
        return notified
    }

    suspend fun minSeq(): Long? = messageDao.minSeq()

    // ------------------------------------------------------------ 消息写入（upsert / 删除 / 已读）

    /**
     * 写入或更新一条消息（以 seq 为主键去重）。
     * - 本地已读状态优先保留（服务端 read_at 为空时不清空本地已读）。
     * - 返回 NEW / UPDATED（内容变化，需要重新提示通知）/ UNCHANGED。
     */
    suspend fun upsertFromServer(dto: MessageDto): UpsertResult {
        if (dto.id.isEmpty() || dto.seq <= 0L) return UpsertResult.UNCHANGED
        val existing = messageDao.bySeq(dto.seq) ?: messageDao.byId(dto.id)
        var entity = dto.toEntity()
        if (existing != null && existing.readAt != null && entity.readAt == null) {
            entity = entity.copy(readAt = existing.readAt)
        }
        val contentDiff = existing == null || contentChanged(existing, entity)
        val readDiff = existing != null && existing.readAt != entity.readAt
        if (existing == null || contentDiff || readDiff) {
            messageDao.upsert(entity)
        }
        bumpLastSeq(dto.seq)
        return when {
            existing == null -> UpsertResult.NEW
            contentDiff -> UpsertResult.UPDATED
            else -> UpsertResult.UNCHANGED
        }
    }

    private fun contentChanged(a: MessageEntity, b: MessageEntity): Boolean =
        a.title != b.title ||
            a.body != b.body ||
            a.format != b.format ||
            a.priority != b.priority ||
            a.actionsJson != b.actionsJson ||
            a.tagsJson != b.tagsJson ||
            a.updatedAt != b.updatedAt ||
            a.sourceName != b.sourceName ||
            a.clickUrl != b.clickUrl ||
            a.code != b.code

    /** 本地查询；不存在时向服务端 GET /messages/{id} 补一条（深链冷启动场景）。 */
    suspend fun fetchAndStore(id: String): MessageEntity? {
        val dto = try {
            api.getMessage(id)
        } catch (_: Exception) {
            null
        } ?: return null
        upsertFromServer(dto)
        return messageDao.byId(id)
    }

    /** 标已读：本地先更新（不阻塞），再尽力同步服务端。 */
    suspend fun markRead(id: String) {
        val local = messageDao.byId(id) ?: fetchAndStore(id)
        if (local != null && local.readAt == null) {
            messageDao.setReadAt(id, nowIso(), local.updatedAt)
        }
        try {
            api.markRead(id)
        } catch (e: ApiException) {
            if (e.httpStatus == 401) throw e
        } catch (_: Exception) {
        }
    }

    suspend fun markUnread(id: String) {
        val local = messageDao.byId(id)
        messageDao.setReadAt(id, null, local?.updatedAt ?: nowIso())
        try {
            api.markUnread(id)
        } catch (e: ApiException) {
            if (e.httpStatus == 401) throw e
        } catch (_: Exception) {
        }
    }

    suspend fun readAll(sourceId: Long? = null): Int {
        val res = api.readAll(sourceId)
        val now = nowIso()
        if (sourceId == null) messageDao.markAllRead(now) else messageDao.markSourceRead(sourceId, now)
        return res.updated
    }

    /** 删除消息：先调服务端（404 视为已删除），再删本地；返回被删消息的 seq（用于取消通知）。 */
    suspend fun deleteMessage(id: String): Long? {
        val local = messageDao.byId(id)
        try {
            api.deleteMessage(id)
        } catch (e: ApiException) {
            if (e.httpStatus == 401) throw e
            if (e.httpStatus != 404) throw e
        }
        if (local != null) messageDao.deleteBySeq(local.seq) else messageDao.deleteById(id)
        return local?.seq
    }

    /** WS message_delete 帧：只删本地。 */
    suspend fun deleteLocal(id: String, seq: Long) {
        if (seq > 0L) messageDao.deleteBySeq(seq)
        messageDao.deleteById(id)
    }

    // ------------------------------------------------------------ 来源

    suspend fun refreshSources(): List<SourceDto> {
        val res = api.sources()
        sourceDao.clear()
        sourceDao.upsertAll(res.items.map { it.toEntity() })
        return res.items
    }

    suspend fun refreshSourcesSilently() {
        if (cache.token == null) return
        try {
            refreshSources()
        } catch (_: Exception) {
        }
    }

    // ------------------------------------------------------------ 设置（免打扰时段）

    suspend fun fetchSettings(): SettingsDto = api.getSettings()

    suspend fun saveQuietHours(patch: QuietHoursPatch): SettingsDto =
        api.patchSettings(SettingsPatchRequest(quietHours = patch))
}

// ------------------------------------------------------------------ DTO ↔ Entity 映射

fun MessageDto.toEntity(): MessageEntity {
    val src = source ?: MessageSourceDto()
    return MessageEntity(
        seq = seq,
        id = id,
        sourceId = src.id,
        sourceSlug = src.slug,
        sourceName = src.name,
        sourceIcon = src.icon,
        sourceColor = src.color,
        title = title,
        body = body,
        format = format,
        priority = priority,
        tagsJson = AppJson.encodeToString(ListSerializer(String.serializer()), tags),
        actionsJson = AppJson.encodeToString(ListSerializer(ActionDto.serializer()), actions),
        sourceJson = AppJson.encodeToString(MessageSourceDto.serializer(), src),
        clickUrl = clickUrl,
        code = code,
        createdAt = createdAt,
        updatedAt = updatedAt,
        expiresAt = expiresAt,
        readAt = readAt,
        notifyAt = notifyAt,
        notifiedAt = notifiedAt
    )
}

fun MessageEntity.toDto(): MessageDto {
    val src = try {
        AppJson.decodeFromString(MessageSourceDto.serializer(), sourceJson)
    } catch (_: Exception) {
        null
    } ?: MessageSourceDto(
        id = sourceId,
        slug = sourceSlug,
        name = sourceName,
        icon = sourceIcon,
        color = sourceColor
    )
    val tags = try {
        AppJson.decodeFromString(ListSerializer(String.serializer()), tagsJson)
    } catch (_: Exception) {
        emptyList()
    }
    val actions = try {
        AppJson.decodeFromString(ListSerializer(ActionDto.serializer()), actionsJson)
    } catch (_: Exception) {
        emptyList()
    }
    return MessageDto(
        id = id,
        seq = seq,
        source = src,
        title = title,
        body = body,
        format = format,
        priority = priority,
        tags = tags,
        actions = actions,
        clickUrl = clickUrl,
        code = code,
        createdAt = createdAt,
        updatedAt = updatedAt,
        expiresAt = expiresAt,
        readAt = readAt,
        notifyAt = notifyAt,
        notifiedAt = notifiedAt
    )
}

fun SourceDto.toEntity(): SourceEntity = SourceEntity(
    id = id,
    slug = slug,
    name = name,
    icon = icon,
    color = color,
    defaultPriority = defaultPriority,
    enabled = enabled,
    tokenPrefix = tokenPrefix,
    createdAt = createdAt
)

fun SourceEntity.toDto(): SourceDto = SourceDto(
    id = id,
    slug = slug,
    name = name,
    icon = icon,
    color = color,
    defaultPriority = defaultPriority,
    enabled = enabled,
    tokenPrefix = tokenPrefix,
    createdAt = createdAt
)
