package com.universalnotice.app

import android.app.Application
import android.content.Context
import com.universalnotice.app.data.ApiClient
import com.universalnotice.app.data.AppDatabase
import com.universalnotice.app.data.AppSettings
import com.universalnotice.app.data.Repository
import com.universalnotice.app.data.RuntimeCache
import com.universalnotice.app.notify.NotificationHelper

/** 手工依赖容器：DataStore（AppSettings）、Room（AppDatabase）、ApiClient、Repository。 */
class AppContainer(context: Context) {
    private val appContext = context.applicationContext

    val settings: AppSettings = AppSettings(appContext)
    val db: AppDatabase = AppDatabase.create(appContext)
    val cache: RuntimeCache = RuntimeCache()
    val api: ApiClient = ApiClient(
        baseUrlProvider = { cache.serverUrl },
        tokenProvider = { cache.token }
    )
    val repository: Repository = Repository(appContext, settings, api, db, cache)
}

class UnApp : Application() {

    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        // 提前创建通知渠道（幂等）
        NotificationHelper.ensureChannels(this)
    }
}
