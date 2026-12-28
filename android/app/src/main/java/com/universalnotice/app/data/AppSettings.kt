package com.universalnotice.app.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.universalnotice.app.util.DndBypass
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

// DataStore 委托必须是顶层属性（全进程唯一实例）
private val Context.unotifyDataStore: DataStore<Preferences> by preferencesDataStore(name = "unotify_settings")

/** 本地持久化的全部设置/会话快照。 */
data class AppPrefs(
    val serverUrl: String = "",
    val token: String = "",
    val lastSeq: Long = 0L,
    val keepAlive: Boolean = true,
    val deviceName: String = "",
    val username: String = "",
    val dndBypassMode: String = DndBypass.DEFAULT_MODE
) {
    val loggedIn: Boolean get() = token.isNotEmpty() && serverUrl.isNotEmpty()
}

/**
 * DataStore Preferences：server_url, token, last_seq, keep_alive, device_name, username。
 */
class AppSettings(context: Context) {

    private val appContext = context.applicationContext
    private val ds: DataStore<Preferences> get() = appContext.unotifyDataStore

    val flow: Flow<AppPrefs> = ds.data.map { p ->
        AppPrefs(
            serverUrl = p[K_SERVER_URL] ?: "",
            token = p[K_TOKEN] ?: "",
            lastSeq = p[K_LAST_SEQ] ?: 0L,
            keepAlive = p[K_KEEP_ALIVE] ?: true,
            deviceName = p[K_DEVICE_NAME] ?: "",
            username = p[K_USERNAME] ?: "",
            dndBypassMode = DndBypass.normalizeMode(p[K_DND_BYPASS_MODE])
        )
    }

    suspend fun snapshot(): AppPrefs = flow.first()

    suspend fun saveLogin(
        serverUrl: String,
        token: String,
        username: String,
        keepAlive: Boolean = true,
        deviceName: String? = null
    ) {
        ds.edit { p ->
            p[K_SERVER_URL] = serverUrl
            p[K_TOKEN] = token
            p[K_USERNAME] = username
            p[K_KEEP_ALIVE] = keepAlive
            if (deviceName != null) {
                p[K_DEVICE_NAME] = deviceName
            }
        }
    }

    suspend fun setKeepAlive(enabled: Boolean) {
        ds.edit { it[K_KEEP_ALIVE] = enabled }
    }

    suspend fun setLastSeq(seq: Long) {
        ds.edit { it[K_LAST_SEQ] = seq }
    }

    suspend fun setDeviceName(name: String) {
        ds.edit { it[K_DEVICE_NAME] = name }
    }

    /** 保存勿扰放行范围（归一化后落库）。 */
    suspend fun setDndBypassMode(mode: String) {
        val normalized = DndBypass.normalizeMode(mode)
        ds.edit { it[K_DND_BYPASS_MODE] = normalized }
    }

    /** 退出登录：清 token / username / last_seq / device_name，保留 server_url 与 keep_alive 方便再次登录。 */
    suspend fun clearLogin() {
        ds.edit { p ->
            p.remove(K_TOKEN)
            p.remove(K_USERNAME)
            p.remove(K_LAST_SEQ)
            p.remove(K_DEVICE_NAME)
        }
    }

    companion object {
        private val K_SERVER_URL = stringPreferencesKey("server_url")
        private val K_TOKEN = stringPreferencesKey("token")
        private val K_LAST_SEQ = longPreferencesKey("last_seq")
        private val K_KEEP_ALIVE = booleanPreferencesKey("keep_alive")
        private val K_DEVICE_NAME = stringPreferencesKey("device_name")
        private val K_USERNAME = stringPreferencesKey("username")
        private val K_DND_BYPASS_MODE = stringPreferencesKey("dnd_bypass_mode")
    }
}
