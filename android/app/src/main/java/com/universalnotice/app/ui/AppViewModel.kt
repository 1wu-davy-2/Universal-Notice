package com.universalnotice.app.ui

import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.universalnotice.app.UnApp
import com.universalnotice.app.data.ApiException
import com.universalnotice.app.data.AppPrefs
import com.universalnotice.app.data.MessageDto
import com.universalnotice.app.data.SourceDto
import com.universalnotice.app.data.toDto
import com.universalnotice.app.notify.NotificationHelper
import com.universalnotice.app.service.ConnState
import com.universalnotice.app.service.ConnectionStateBus
import com.universalnotice.app.service.NoticeService
import com.universalnotice.app.util.DndBypass
import com.universalnotice.app.util.QuietHoursValidator
import com.universalnotice.app.util.buildQuietHoursPatch
import com.universalnotice.app.util.isValidServerUrl
import com.universalnotice.app.util.normalizeServerUrl
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

data class LoginUiState(
    val loading: Boolean = false,
    val error: String? = null,
    val info: String? = null
)

/** 免打扰时段设置页状态：加载 / 回填 / 保存 / 错误提示。 */
data class QuietHoursUiState(
    val loading: Boolean = false,
    val loadError: String? = null,
    val saving: Boolean = false,
    val saveError: String? = null,
    val saved: Boolean = false,
    val enabled: Boolean = false,
    val start: String = "23:00",
    val end: String = "09:30",
    val timezone: String = "Asia/Shanghai"
)

/**
 * 应用唯一 ViewModel：登录状态、消息列表/分页/筛选/搜索、已读/删除、sources、设置项。
 * 全部异步工作走 viewModelScope。
 */
class AppViewModel(application: Application) : AndroidViewModel(application) {

    private val app: UnApp = application as UnApp
    private val container = app.container
    private val repo = container.repository
    private val settings = container.settings

    // ------------------------------------------------------------ 基础状态

    private val _prefs = MutableStateFlow(AppPrefs())
    val prefs: StateFlow<AppPrefs> = _prefs

    private val _ready = MutableStateFlow(false)
    val ready: StateFlow<Boolean> = _ready

    val allMessages: StateFlow<List<MessageDto>> = repo.messages
        .map { list -> list.map { it.toDto() } }
        .stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())

    val sources: StateFlow<List<SourceDto>> = repo.sources
        .map { list -> list.map { it.toDto() } }
        .stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())

    val connState: StateFlow<ConnState> = ConnectionStateBus.state
    val lastFrameAt: StateFlow<Long?> = ConnectionStateBus.lastFrameAt

    // ------------------------------------------------------------ 收件箱筛选/分页

    private val _sourceFilter = MutableStateFlow<Long?>(null)
    val sourceFilter: StateFlow<Long?> = _sourceFilter

    private val _unreadOnly = MutableStateFlow(false)
    val unreadOnly: StateFlow<Boolean> = _unreadOnly

    private val _searchInput = MutableStateFlow("")
    val searchInput: StateFlow<String> = _searchInput

    private val _searchIds = MutableStateFlow<Set<String>?>(null)
    val searchActive: StateFlow<Boolean> = _searchIds
        .map { it != null }
        .stateIn(viewModelScope, SharingStarted.Eagerly, false)

    private val _loading = MutableStateFlow(false)
    val loading: StateFlow<Boolean> = _loading

    private val _loadingMore = MutableStateFlow(false)
    val loadingMore: StateFlow<Boolean> = _loadingMore

    private val _hasMore = MutableStateFlow(false)
    val hasMore: StateFlow<Boolean> = _hasMore

    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error

    private val _authExpired = MutableStateFlow(false)
    val authExpired: StateFlow<Boolean> = _authExpired

    private val _login = MutableStateFlow(LoginUiState())
    val loginState: StateFlow<LoginUiState> = _login

    private val _quietHours = MutableStateFlow(QuietHoursUiState())
    val quietHours: StateFlow<QuietHoursUiState> = _quietHours

    /** 系统勿扰放行范围（urgent / high / all），由本地设置映射。 */
    private val _dndBypassMode = MutableStateFlow(DndBypass.DEFAULT_MODE)
    val dndBypassMode: StateFlow<String> = _dndBypassMode

    /** 收件箱可见列表：本地 Room 数据 → 来源筛选 → 未读筛选 → 搜索结果 id 集合，按 seq 倒序。 */
    val visibleMessages: StateFlow<List<MessageDto>> = combine(
        repo.messages,
        _sourceFilter,
        _unreadOnly,
        _searchIds
    ) { list, sourceId, unreadOnly, searchIds ->
        list.asSequence()
            .filter { sourceId == null || it.sourceId == sourceId }
            .filter { !unreadOnly || it.readAt == null }
            .filter { searchIds == null || searchIds.contains(it.id) }
            .map { it.toDto() }
            .sortedByDescending { it.seq }
            .toList()
    }.stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())

    init {
        viewModelScope.launch {
            val initial = repo.prefs()
            _prefs.value = initial
            _dndBypassMode.value = DndBypass.normalizeMode(initial.dndBypassMode)
            applyDndBypassNow()
            _ready.value = true
            settings.flow.collect { p ->
                _prefs.value = p
                _dndBypassMode.value = DndBypass.normalizeMode(p.dndBypassMode)
            }
        }
        viewModelScope.launch {
            repo.refreshSourcesSilently()
        }
    }

    // ------------------------------------------------------------ 登录

    fun savedServerUrl(): String = _prefs.value.serverUrl

    fun testConnection(rawUrl: String) {
        val url = normalizeServerUrl(rawUrl)
        if (!isValidServerUrl(url)) {
            _login.value = LoginUiState(error = MSG_BAD_URL)
            return
        }
        viewModelScope.launch {
            _login.value = LoginUiState(loading = true)
            try {
                val health = repo.testConnection(url)
                val version = health.version.trim()
                _login.value = LoginUiState(info = if (version.isEmpty()) "服务器正常" else "服务器正常 $version")
            } catch (e: Exception) {
                _login.value = LoginUiState(error = friendlyError(e))
            }
        }
    }

    fun login(rawUrl: String, username: String, password: String) {
        val url = normalizeServerUrl(rawUrl)
        if (!isValidServerUrl(url)) {
            _login.value = LoginUiState(error = MSG_BAD_URL)
            return
        }
        if (username.isBlank() || password.isEmpty()) {
            _login.value = LoginUiState(error = "请输入用户名和密码")
            return
        }
        viewModelScope.launch {
            _login.value = LoginUiState(loading = true)
            try {
                val p = repo.login(url, username.trim(), password, deviceLabel())
                onLoggedIn(p)
            } catch (e: Exception) {
                _login.value = LoginUiState(error = friendlyError(e))
            }
        }
    }

    fun pair(rawUrl: String, code: String) {
        val url = normalizeServerUrl(rawUrl)
        if (!isValidServerUrl(url)) {
            _login.value = LoginUiState(error = MSG_BAD_URL)
            return
        }
        val c = code.trim()
        if (c.length != 6 || c.any { !it.isDigit() }) {
            _login.value = LoginUiState(error = "请输入 6 位数字配对码")
            return
        }
        viewModelScope.launch {
            _login.value = LoginUiState(loading = true)
            try {
                val p = repo.pair(url, c, deviceLabel())
                onLoggedIn(p)
            } catch (e: Exception) {
                _login.value = LoginUiState(error = friendlyError(e))
            }
        }
    }

    private suspend fun onLoggedIn(prefs: AppPrefs) {
        _prefs.value = prefs
        _login.value = LoginUiState()
        _error.value = null
        _authExpired.value = false
        val ctx = getApplication<Application>()
        if (prefs.keepAlive) {
            NoticeService.start(ctx)
        }
        viewModelScope.launch {
            repo.refreshSilently(30)
            repo.refreshSourcesSilently()
        }
    }

    private fun deviceLabel(): String {
        val manufacturer = Build.MANUFACTURER.orEmpty().trim()
        val model = Build.MODEL.orEmpty().trim()
        val label = "$manufacturer $model".trim()
        return if (label.isEmpty()) "Android" else label.take(64)
    }

    // ------------------------------------------------------------ 收件箱

    fun refresh() {
        if (_loading.value) return
        viewModelScope.launch {
            _loading.value = true
            _error.value = null
            try {
                val res = repo.refresh(30)
                _hasMore.value = res.hasMore
                repo.refreshSourcesSilently()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _loading.value = false
            }
        }
    }

    fun loadMore() {
        if (_loading.value || _loadingMore.value || !_hasMore.value) return
        viewModelScope.launch {
            _loadingMore.value = true
            try {
                val minSeq = repo.minSeq()
                if (minSeq == null || minSeq <= 1L) {
                    _hasMore.value = false
                    return@launch
                }
                val res = repo.loadMore(minSeq, 30)
                _hasMore.value = res.hasMore
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _loadingMore.value = false
            }
        }
    }

    fun setSourceFilter(id: Long?) {
        _sourceFilter.value = id
    }

    fun setUnreadOnly(value: Boolean) {
        _unreadOnly.value = value
    }

    fun onSearchInputChange(value: String) {
        _searchInput.value = value.take(64)
    }

    fun submitSearch() {
        val q = _searchInput.value.trim()
        if (q.isEmpty()) {
            clearSearch()
            return
        }
        viewModelScope.launch {
            _loading.value = true
            _error.value = null
            try {
                val res = repo.search(q, 50)
                for (m in res.items) {
                    repo.upsertFromServer(m)
                }
                _searchIds.value = res.items.map { it.id }.toSet()
            } catch (e: Exception) {
                handleError(e)
            } finally {
                _loading.value = false
            }
        }
    }

    fun clearSearch() {
        _searchInput.value = ""
        _searchIds.value = null
    }

    // ------------------------------------------------------------ 详情 / 操作

    fun markRead(id: String) {
        viewModelScope.launch {
            try {
                repo.markRead(id)
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun markUnread(id: String) {
        viewModelScope.launch {
            try {
                repo.markUnread(id)
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun readAll() {
        viewModelScope.launch {
            try {
                repo.readAll(null)
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    fun deleteMessage(id: String) {
        viewModelScope.launch {
            try {
                val seq = repo.deleteMessage(id)
                if (seq != null) {
                    NotificationHelper.cancel(getApplication(), seq)
                }
            } catch (e: Exception) {
                handleError(e)
            }
        }
    }

    // ------------------------------------------------------------ 设置

    fun setKeepAlive(enabled: Boolean) {
        viewModelScope.launch {
            settings.setKeepAlive(enabled)
            _prefs.value = repo.prefs()
            val ctx = getApplication<Application>()
            if (enabled) {
                NoticeService.start(ctx)
            } else {
                NoticeService.stop(ctx)
            }
        }
    }

    fun reconnect() {
        NoticeService.reconnect(getApplication())
    }

    fun sendTestNotification() {
        NotificationHelper.showTestNotification(getApplication())
    }

    // ------------------------------------------------------------ 勿扰放行

    /** 保存勿扰放行范围并立即写入通知渠道（未授权时 Helper 内部不落渠道）。 */
    fun setDndBypassMode(mode: String) {
        val normalized = DndBypass.normalizeMode(mode)
        _dndBypassMode.value = normalized
        viewModelScope.launch {
            settings.setDndBypassMode(normalized)
            NotificationHelper.applyDndBypass(getApplication(), normalized)
        }
    }

    /** 启动时按本地已保存的模式应用一次渠道放行规则。 */
    private fun applyDndBypassNow() {
        try {
            NotificationHelper.applyDndBypass(getApplication(), _dndBypassMode.value)
        } catch (_: Exception) {
        }
    }

    // ------------------------------------------------------------ 免打扰时段

    /** 进入设置页拉取 GET /api/v1/settings，失败保留错误行 + 可重试，不崩。 */
    fun loadSettings() {
        if (_quietHours.value.loading) return
        viewModelScope.launch {
            _quietHours.value = _quietHours.value.copy(loading = true, loadError = null)
            try {
                val res = repo.fetchSettings()
                val q = res.quietHours
                _quietHours.value = QuietHoursUiState(
                    enabled = q.enabled,
                    start = q.start,
                    end = q.end,
                    timezone = q.timezone
                )
            } catch (e: Exception) {
                _quietHours.value = _quietHours.value.copy(
                    loading = false,
                    loadError = friendlyError(e)
                )
            }
        }
    }

    /** 本地编辑回填（开关 / 开始 / 结束 / 时区），不触网。 */
    fun updateQuietHours(enabled: Boolean? = null, start: String? = null, end: String? = null, timezone: String? = null) {
        val cur = _quietHours.value
        _quietHours.value = cur.copy(
            enabled = enabled ?: cur.enabled,
            start = start ?: cur.start,
            end = end ?: cur.end,
            timezone = timezone ?: cur.timezone,
            saveError = null
        )
    }

    /** 客户端校验通过后 PATCH /api/v1/settings；成功用返回的完整对象回填。 */
    fun saveQuietHours() {
        val cur = _quietHours.value
        val validationError = QuietHoursValidator.validate(cur.start, cur.end, cur.timezone)
        if (validationError != null) {
            _quietHours.value = cur.copy(saveError = validationError)
            return
        }
        viewModelScope.launch {
            _quietHours.value = cur.copy(saving = true, saveError = null)
            try {
                val patch = buildQuietHoursPatch(cur.enabled, cur.start, cur.end, cur.timezone)
                val res = repo.saveQuietHours(patch)
                val q = res.quietHours
                _quietHours.value = QuietHoursUiState(
                    enabled = q.enabled,
                    start = q.start,
                    end = q.end,
                    timezone = q.timezone,
                    saved = true
                )
            } catch (e: Exception) {
                val msg = friendlyError(e)
                _quietHours.value = _quietHours.value.copy(
                    saving = false,
                    saveError = msg.ifBlank { "保存失败" }
                )
            }
        }
    }

    /** 清除「已保存」Toast 标记（UI 消费后调用）。 */
    fun clearQuietHoursSaved() {
        _quietHours.value = _quietHours.value.copy(saved = false)
    }

    fun logout() {
        viewModelScope.launch {
            try {
                repo.logout()
            } catch (_: Exception) {
            }
            NoticeService.stop(getApplication())
            _prefs.value = repo.prefs()
            _sourceFilter.value = null
            _unreadOnly.value = false
            _searchIds.value = null
            _searchInput.value = ""
            _error.value = null
            _authExpired.value = false
            _hasMore.value = false
            _login.value = LoginUiState()
            _quietHours.value = QuietHoursUiState()
        }
    }

    fun clearError() {
        _error.value = null
    }

    private fun handleError(e: Exception) {
        if (e is ApiException && e.httpStatus == 401) {
            _authExpired.value = true
            _error.value = "登录已失效，请重新登录"
        } else {
            _error.value = friendlyError(e)
        }
    }

    private fun friendlyError(e: Exception): String = when (e) {
        is ApiException -> e.message ?: e.code
        else -> e.message ?: "操作失败，请稍后重试"
    }

    companion object {
        private const val MSG_BAD_URL = "服务器地址需以 http:// 或 https:// 开头"
    }
}
