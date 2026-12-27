# 任务 02 · Android 客户端（Kotlin + Compose + 常驻 WebSocket）

> 你是 WorkBuddy 执行者。本任务是「万能通知 Universal Notice」的 Android App。**先读完本文件与契约，再动手。**

## 0. 工作目录与必读

- 仓库根：`E:\home\Universal Notice\Universal Notice`（下称 `<根>`）
- 必读（只读）：`<根>\docs\02-架构与接口契约.md`（重点 §0、§3、§4、§5）、`<根>\contracts\ws-protocol.md`、`<根>\contracts\openapi.json`
- 只能写：`<根>\android\**` 和 `<根>\workbuddy\reports\02-android-app.md`
- 禁止：改其它目录 / `docs/` / `contracts/` / 根 `README.md`；`git add/commit/push`；安装/修改系统级工具链。

## ⚠️ 本机环境警告（必读）

这台 Windows 机器只有 **JDK 11**，**没有 Android SDK、没有 Gradle、没有 adb**。**不要尝试安装 Android Studio/SDK/JDK17**（耗时且可能失败）。代码最终由 GitHub Actions（`ubuntu-latest`，JDK17 + Gradle 8.11.1，任务 04 写的 `ci.yml`）执行 `gradle -p android testDebugUnitTest assembleDebug` 编译。
因此：**没有编译器兜底，请把代码写得保守、简单、逐 import 核对**；不要用实验性/冷门 API；不要写"大概能编译"的猜测代码。在报告里如实写明"未在本机编译，待 CI 验证"。

## 1. 工程位置与固定版本（必须严格遵守，否则 CI 会挂）

```
android/
├── settings.gradle.kts      # pluginManagement/dependencyResolutionManagement 用 google() mavenCentral() gradlePluginPortal()
├── build.gradle.kts         # 仅声明 plugins ... apply false
├── gradle.properties        # android.useAndroidX=true; org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8; android.nonTransitiveRClass=true
├── gradle/wrapper/gradle-wrapper.properties   # distributionUrl=https\://services.gradle.org/distributions/gradle-8.11.1-bin.zip
├── gradlew / gradlew.bat    # 可选（若无 wrapper jar 就别放半截脚本；见下）
├── gradle/wrapper/gradle-wrapper.jar          # 可选：尝试从 https://raw.githubusercontent.com/gradle/gradle/v8.11.1/gradle/wrapper/gradle-wrapper.jar 下载（≤70KB），失败就整个 wrapper 不放，在 README 说明用 Gradle 8.11.1 或 Android Studio 打开；CI 不依赖 wrapper
├── README.md                # 简短：环境要求、如何构建、如何装 APK
└── app/
    ├── build.gradle.kts
    ├── proguard-rules.pro
    └── src/
        ├── main/
        │   ├── AndroidManifest.xml
        │   ├── java/com/universalnotice/app/...   （见 §2 结构）
        │   └── res/...
        └── test/java/com/universalnotice/app/...  （3 个纯 JVM 单测）
```

**插件版本（根 `build.gradle.kts`）**：`com.android.application` **8.7.3**、`org.jetbrains.kotlin.android` **2.0.21**、`org.jetbrains.kotlin.plugin.compose` **2.0.21**、`org.jetbrains.kotlin.plugin.serialization` **2.0.21**、`com.google.devtools.ksp` **2.0.21-1.0.28**。

**`app/build.gradle.kts`**：`namespace = "com.universalnotice.app"`、`applicationId = "com.universalnotice.app"`、`compileSdk = 35`、`minSdk = 26`、`targetSdk = 35`、`versionCode = 1`、`versionName = "1.0.0"`；`compileOptions`/`kotlinOptions` 都用 **Java 17**；`buildFeatures { compose = true; buildConfig = true }`；`packaging { resources { excludes += "/META-INF/{AL2.0,LGPL2.1}" } }`。

依赖（版本照抄，避免解析失败）：
```
implementation(platform("androidx.compose:compose-bom:2024.12.01"))
implementation("androidx.compose.ui:ui"); implementation("androidx.compose.ui:ui-graphics")
implementation("androidx.compose.ui:ui-tooling-preview"); implementation("androidx.compose.material3:material3")
implementation("androidx.compose.material:material-icons-core")
implementation("androidx.activity:activity-compose:1.9.3")
implementation("androidx.navigation:navigation-compose:2.8.5")
implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
implementation("androidx.core:core-ktx:1.15.0")
implementation("androidx.datastore:datastore-preferences:1.1.1")
implementation("androidx.room:room-runtime:2.6.1"); implementation("androidx.room:room-ktx:2.6.1")
ksp("androidx.room:room-compiler:2.6.1")
implementation("com.squareup.okhttp3:okhttp:4.12.0")
implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
implementation("io.noties.markwon:core:4.6.2"); implementation("io.noties.markwon:ext-tables:4.6.2"); implementation("io.noties.markwon:linkify:4.6.2")
debugImplementation("androidx.compose.ui:ui-tooling")
testImplementation("junit:junit:4.13.2")
```
不要引入 Hilt、Coil、Retrofit、WorkManager 等额外库（导航只用上面列出的 `navigation-compose`，状态管理自己手写轻量 ViewModel/容器）。

## 2. 代码结构与功能要求（对照契约 §5 逐条实现）

```
com.universalnotice.app
├── UnApp.kt                 # Application：持有 AppContainer（DataStore、DB、ApiClient、Repository）
├── MainActivity.kt          # ComponentActivity + setContent；处理深链 unotify://message/{id} 与 extra "message_id"（onCreate + onNewIntent）
├── CopyActivity.kt          # 透明 Activity：读 extra value/label → 写剪贴板 → Toast("已复制：<value>") → finish()
├── BootReceiver.kt          # BOOT_COMPLETED → 若已登录且 keepAlive → ContextCompat.startForegroundService(NoticeService)，整体 try/catch
├── data/
│   ├── Models.kt            # @Serializable DTO：MessageDto(含 source/tags/actions)、SourceDto、ActionDto、Login/Pair/Me/PairingCode/MessageList/ReadState/NotifyResponse 等；字段名用 @SerialName 对齐契约（snake_case）
│   ├── ApiClient.kt         # OkHttp + kotlinx.serialization；Json{ ignoreUnknownKeys=true; explicitNulls=false; coerceInputValues=true }
│   ├── AppSettings.kt       # DataStore Preferences：server_url, token, last_seq(Long), keep_alive(Boolean), device_name, username
│   ├── AppDb.kt             # Room：MessageEntity(seq 主键 + 全字段 + sourceJson/tagsJson/actionsJson/readAt/updatedAt), SourceEntity, MessageDao, SourceDao, AppDatabase(exportSchema=false)
│   └── Repository.kt        # 统一数据入口：网络 + Room + DataStore 协同（登录、配对、拉取消息、补拉 after_seq、markRead、删除、sources、testConnection）
├── service/
│   ├── ConnectionState.kt   # object ConnectionStateBus { val state: MutableStateFlow<ConnState>; val lastFrameAt: MutableStateFlow<Long?> }，ConnState: Disconnected/Connecting/Connected/Reconnecting(attempt)
│   ├── WsConnection.kt      # OkHttp WebSocket 封装：连接、重连退避、心跳、NetworkCallback
│   └── NoticeService.kt     # 前台服务（见下）
├── notify/
│   ├── NotificationHelper.kt # 渠道创建、发通知、取消、构建 actions、纯文本摘要
│   └── CodeExtractor.kt     # 纯 Kotlin 正则提取验证码（可 JVM 单测）
├── util/
│   ├── PlainText.kt         # 纯 Kotlin：markdownToPlain / htmlToPlain（含常见实体解码）/ preview/truncate
│   └── Urls.kt              # normalizeServerUrl / buildWsUrl(serverUrl, sinceSeq) / wsToHttp
└── ui/
    ├── AppViewModel.kt      # AndroidViewModel：登录状态、消息列表/分页/筛选/搜索、已读/删除、sources、设置项；用 viewModelScope
    ├── UniversalNoticeApp.kt # 根 Composable：未登录 → LoginScreen；已登录 → NavHost（inbox / detail/{id} / settings / hyperos）
    ├── LoginScreen.kt       # 服务器地址 + 「密码登录 / 配对码」两个 Tab + 测试连接 + 提交；成功后申请 POST_NOTIFICATIONS（SDK>=33）并启动保活服务
    ├── InboxScreen.kt       # 顶部连接状态 + 刷新；来源筛选 chips（含"全部"）+ 未读开关 + 搜索；列表卡片（来源 emoji 名称/时间/标题/两行摘要/未读点/优先级色条）；滑到底加载更多（before_seq）；空态
    ├── DetailScreen.kt      # 标题/来源/时间/标签；actions 按钮行（copy → 直接写剪贴板 + Toast；open → 浏览器）；正文按 format 渲染（见下）；进入即标已读
    ├── SettingsScreen.kt    # 服务器/账号/连接状态/最后收帧时间；「保持后台连接」开关；「重新连接」；「发送测试通知」(本地发一条模拟通知)；入口：HyperOS 设置指引；退出登录
    ├── HyperOsGuideScreen.kt # 图文步骤 + 按钮：通知设置(ACTION_APP_NOTIFICATION_SETTINGS)、忽略电池优化(ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS，异常回退 ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)、应用详情(ACTION_APPLICATION_DETAILS_SETTINGS)、尝试跳 MIUI 自启动页(miui.intent.action.OP_AUTO_START 或 com.miui.securitycenter，try/catch)
    └── Theme.kt             # Material3 明/暗配色（isSystemInDarkTheme）
```

### 2.1 AndroidManifest 要点
- 权限：`INTERNET`、`ACCESS_NETWORK_STATE`、`POST_NOTIFICATIONS`、`FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_DATA_SYNC`、`RECEIVE_BOOT_COMPLETED`、`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`。
- `<application android:name=".UnApp" android:usesCleartextTraffic="true" ...>`（允许局域网 http 自建服务器；文档会提示生产用 HTTPS）。
- `MainActivity`：`exported=true`、`launchMode="singleTop"`、`theme=@style/Theme.UniversalNotice`；MAIN/LAUNCHER intent-filter；`VIEW` + `scheme="unotify" host="message"`。
- `CopyActivity`：`exported=false`、`excludeFromRecents=true`、`noHistory=true`、`theme=@style/Theme.UniversalNotice.Transparent`。
- `NoticeService`：`exported=false`、`foregroundServiceType="dataSync"`。
- `BootReceiver`：`exported=true` + `BOOT_COMPLETED`。
- 资源：`res/drawable/ic_stat_notice.xml`（白色铃铛 vector，24dp）、`res/drawable/ic_launcher_foreground.xml`、`res/mipmap-anydpi-v26/ic_launcher.xml` 与 `ic_launcher_round.xml`（adaptive-icon：背景色 `@color/ic_launcher_bg` + 前景 vector）、`res/values/{strings,colors,themes}.xml`（`Theme.UniversalNotice` 继承 `android:Theme.Material.Light.NoActionBar`；`Theme.UniversalNotice.Transparent` 继承 `android:Theme.Translucent.NoTitleBar`）。

### 2.2 网络层
- `ApiClient(baseUrl, tokenProvider)`：`suspend fun`；`withContext(Dispatchers.IO)` + `call.execute()`；统一抛 `ApiException(code, message, httpStatus)`（解析 `{"error":{"code","message"}}`）；401 时由上层处理为"登录失效"。
- 接口：`POST /api/v1/auth/login`、`POST /api/v1/auth/pair`、`GET /api/v1/auth/me`、`GET /healthz`、`GET /api/v1/messages?limit=&before_seq=&after_seq=&source_id=&unread=&q=`、`POST /messages/{id}/read|unread`、`POST /messages/read-all`、`DELETE /messages/{id}`、`GET /api/v1/sources`。
- `buildWsUrl(serverUrl, sinceSeq)`：去尾部 `/`；`https→wss`、`http→ws`；`/api/v1/ws?since_seq=<n>`。**纯函数放 `Urls.kt`，写单测。**

### 2.3 前台服务 `NoticeService`（核心）
- `onCreate`：创建渠道（`connection` IMPORTANCE_LOW 无声音，其余见下）；`onStartCommand`：立即 `startForeground(1, buildConnectionNotification())`（**5 秒内**），返回 `START_STICKY`；`onDestroy` 取消协程、断开 WS。
- 连接逻辑放 `WsConnection`：
  - `OkHttpClient.Builder().connectTimeout(15s).readTimeout(0).writeTimeout(15s).pingInterval(20, SECONDS)`（协议层 ping 由 OkHttp 自动回 pong）。
  - 建连：`Request.Builder().url(buildWsUrl(serverUrl, lastSeq)).header("Authorization", "Bearer $token").build()`。
  - 打开后（onOpen 只是 TCP/WS 建立）→ 等待 `hello`；收到任意帧 → 重置退避、更新 `ConnectionStateBus.lastFrameAt`、`state=Connected`。
  - 每 25s 发 `{"type":"ping","t":<ms>}`（协程 `while(isActive){ delay(25_000); ws.send(...) }`）。
  - **60s 没收到任何帧** → 主动 `ws.cancel()` 触发重连。
  - 断线退避：1,2,4,8,16,30,60 秒 + ±20% 抖动；`ConnectivityManager.registerDefaultNetworkCallback` 的 `onAvailable` → 立即重连（注意反注册）。
  - 帧处理（切到 `Dispatchers.IO` 后调 Repository）：
    - `hello`：记 `server_version/latest_seq`；若 `latest_seq > lastSeq` 调 `GET /messages?after_seq=lastSeq&limit=200` 补拉（按 seq 去重）。
    - `message` / `message_update`：upsert Room；调用 `NotificationHelper.showMessage(...)`（`message_update` 用同一通知 ID 重发）；更新 `last_seq`。
    - `message_delete`：删本地、`NotificationHelper.cancel(seq)`。
    - `sync_complete`：记录 `last_seq=max(last_seq, latest_seq)`。
- 服务启动入口封装 `NoticeService.start(context)` / `stop(context)`（用 `ContextCompat.startForegroundService`）。
- `Settings` 里"保持后台连接"开启后，App 回前台/登录后都确保服务在跑；关闭则 `stopService`。

### 2.4 通知 `NotificationHelper`
- 渠道（`NotificationChannel`，API 26+）：`messages_low` (IMPORTANCE_LOW, "低优先级通知")、`messages_default` (IMPORTANCE_DEFAULT, "普通通知")、`messages_high` (IMPORTANCE_HIGH, "高优先级通知")、`connection` (IMPORTANCE_LOW, "连接状态", `setShowBadge(false)`)。priority 1–2→low，3→default，4–5→high。
- `showMessage(msg)`：
  - 通知 ID = `msg.seq.toInt()`；标题 = `"${source.icon} ${source.name}" + (if (title.isNotEmpty()) " · $title" else "")`；
  - 正文 = `PlainText.notifySummary(body, format)`（markdown 去标记、html 去标签、截断 1500 字）；`BigTextStyle`；
  - `setSmallIcon(R.drawable.ic_stat_notice)`、`setColor(parseColorSafe(source.color))`、`setAutoCancel(true)`、`setOnlyAlertOnce(true)`、`setCategory(NotificationCompat.CATEGORY_MESSAGE)`、`setVisibility(NotificationCompat.VISIBILITY_PRIVATE)`、`setShowWhen(true)`（`setWhen` 用 `updated_at` 解析出的毫秒，解析失败用当前时间）；
  - contentIntent：`Intent(Intent.ACTION_VIEW, Uri.parse("unotify://message/${msg.id}"), context, MainActivity::class.java)` + `FLAG_ACTIVITY_NEW_TASK | FLAG_ACTIVITY_SINGLE_TOP`，`PendingIntent.getActivity(ctx, msg.seq, intent, FLAG_UPDATE_CURRENT or FLAG_IMMUTABLE)`；
  - actions：取 `msg.actions`（最多 3 个）；若为空且 `msg.code != null` → 加 `copy 复制验证码`；若仍为空 → `CodeExtractor.extract("${msg.title}\n${PlainText.summary(msg.body, msg.format)}")` 命中才加；
    - `copy`：`PendingIntent.getActivity(ctx, 100000 + msg.seq*4 + i, CopyActivity.intent(ctx, label, value), FLAG_UPDATE_CURRENT or FLAG_IMMUTABLE)`；
    - `open`：`PendingIntent.getActivity` → `Intent(ACTION_VIEW, Uri.parse(value))`（只接受 http/https，否则跳过）。
  - 用 `NotificationManagerCompat.from(ctx).notify(id, notification)`；`POST_NOTIFICATIONS` 未授权时静默 return（先 `areNotificationsEnabled()` 判断或 try/catch SecurityException）。
- `cancel(seq)` → `NotificationManagerCompat.cancel(seq)`。
- 连接常驻通知：ID 固定 1，channel `connection`，`setOngoing(true)`、`setSilent(true)`、标题"万能通知"、文本"正在保持连接（点击打开）"、contentIntent 打开 MainActivity；加 action "断开"（可选，服务内 `PendingIntent.getService` ACTION_STOP → stopSelf）。
- `CopyActivity`：`onCreate` 里读 `label`/`value`，`getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText(label.ifEmpty { "内容" }, value))`，`Toast.makeText(applicationContext, "已复制：$value", Toast.LENGTH_SHORT).show()`，`finish()`。**绝不能用 BroadcastReceiver 写剪贴板**（Android 10+ 后台限制）。使用 `kotlin.system.exitProcess` 不需要。

### 2.5 正文渲染（DetailScreen）
- `text`：`SelectionContainer { Text(body) }`（可选中复制）。
- `markdown`：`AndroidView` 包一个 `TextView`（`textSize = 15f; setTextIsSelectable(true); movementMethod = LinkMovementMethod.getInstance()`）；`Markwon.builder(context).usePlugin(TablePlugin.create(context)).usePlugin(LinkifyPlugin.create()).build()` 在 `update` 里 `markwon.setMarkdown(textView, body)`；加 `LinkResolver`/`LinkMovementMethod` 让 http/https 链接用 `Intent(ACTION_VIEW)` 打开（try/catch）。只 import 已声明的依赖（`io.noties.markwon.Markwon`、`io.noties.markwon.ext.tables.TablePlugin`、`io.noties.markwon.linkify.LinkifyPlugin`），不要用没加的扩展包（如 StrikethroughPlugin）。
- `html`：`AndroidView(factory = { WebView(it).apply { settings.javaScriptEnabled = false; settings.domStorageEnabled = false; settings.allowFileAccess = false; settings.allowContentAccess = false; settings.blockNetworkImage = true; settings.blockNetworkLoads = true; settings.loadWithOverviewMode = true; settings.useWideViewPort = true; setBackgroundColor(Color.TRANSPARENT); webViewClient = WebViewClient() } }, update = { it.loadDataWithBaseURL(null, wrapHtml(body), "text/html", "utf-8", null) })`；`wrapHtml`：`<meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:12px;font:15px/1.6 -apple-system,sans-serif;color:#1f2328;word-break:break-word} pre{background:#f6f8fa;padding:10px;overflow:auto;border-radius:8px} code{font-family:monospace} table{border-collapse:collapse} td,th{border:1px solid #d0d7de;padding:4px 8px} blockquote{border-left:3px solid #d0d7de;margin:0;padding-left:10px;color:#57606a} @media(prefers-color-scheme:dark){body{color:#e6edf3} pre{background:#161b22} td,th{border-color:#30363d}}</style>` + body。
- `code`：等宽字体（`FontFamily.Monospace`）、浅色容器、可选大号显示 + "复制"按钮（`ClipboardManager` from Activity context 可直接写，因为在前台）。
- actions 按钮行：Compose `Button`/`OutlinedButton` 横向排（`FlowRow` 可用 `androidx.compose.foundation.layout.FlowRow` 需 `@OptIn(ExperimentalLayoutApi::class)`；嫌不确定就用 `Row` + `horizontalScroll`）。

### 2.6 登录 / 权限 / 首页 / 设置
- 登录页：输入 `https://notice.example.com`（校验以 `http://` 或 `https://` 开头）；Tab1 用户名+密码 → `login`；Tab2 6 位配对码 → `pair`（`device_name = "${Build.MANUFACTURER} ${Build.MODEL}"`）；"测试连接" → `GET /healthz` 显示 `服务器正常 v1.0.0`。成功后保存 `server_url/token/username/keep_alive=true` → 若 SDK>=33 且未授权则请求 `POST_NOTIFICATIONS` → `NoticeService.start()` → 进入收件箱。
- 收件箱：进入时 `refresh()`：先读 Room 缓存显示，再 `GET /messages?limit=30` 合并；列表项点击 → 详情（同时 `POST /{id}/read`，本地 `read_at` 更新）；长按或滑出删除（简单做法：卡片右侧删除图标 + 确认 Dialog → `DELETE /messages/{id}`）；空态提示"暂无通知，去控制台生成来源 Token 推一条试试"。过滤（来源/未读）优先本地对已加载数据过滤；搜索调接口 `q`（点搜索/回车触发）。
- 详情：`markRead` 调接口，失败不阻塞；`open` action 用 `Intent(ACTION_VIEW, Uri.parse(value))` try/catch。
- 设置页："保持后台连接" 开关（DataStore）；连接状态（来自 `ConnectionStateBus.state`：已连接/连接中/重连中(第 n 次)/已断开；最后收帧时间）；"重新连接"（重启服务）；"发送测试通知"（本地 `NotificationHelper` 发一条演示消息，含 copy action，便于验证通知与复制）；"HyperOS 设置指引"；"退出登录"（`POST /auth/logout` 尽力而为 → 清 DataStore → 停服务 → 回登录页）。
- `HyperOsGuideScreen`：逐条列出契约 §5 / 调研报告里的设置项，并配 4 个跳转按钮（都 try/catch，失败 Toast 提示"请手动到系统设置里打开"）。

## 3. 单元测试（JVM，可被 CI `gradle -p android testDebugUnitTest` 执行，不能依赖 Android 框架类）
- `CodeExtractorTest`：中文"验证码：123456"/"您的校验码是 482913，10 分钟内有效"/"G-482913"/英文 "Your verification code is 123456"/"OTP: 9283" 命中；"订单号 20261227 已发货"、"价格 99 元" 不命中；有 `code` 字段时不依赖提取（提取函数本身只测文本）。
- `PlainTextTest`：markdown（标题/加粗/代码块/链接/列表）转纯文本；html（`<p>a <b>b</b></p><script>x</script>` → 不含标签/脚本）；实体解码（`&amp; &#39; &nbsp;`）；截断长度。
- `UrlsTest`：`https://a.com/` + 12 → `wss://a.com/api/v1/ws?since_seq=12`；`http://192.168.1.2:8080` → `ws://192.168.1.2:8080/api/v1/ws?since_seq=0`；`normalizeServerUrl(" a.com ")` 处理（无协议时按 https? 直接原样返回并让 UI 校验也行——统一为"trim + 去尾斜杠"）。

## 4. 自检（本地能做的）
- 无法编译：**逐文件复核 import 与包名**；可用 PowerShell 粗略检查所有 `.kt` 里 `package` 与目录一致、括号配对。
- `gradle-wrapper.jar` 下载：若成功，`gradlew.bat` 等保留；失败就删掉 wrapper 脚本与 properties，避免"半截 wrapper"，在 `android/README.md` 写："用 Gradle 8.11.1 或 Android Studio 打开；CI 直接调用 gradle"。
- 报告里写清楚哪些是本机验证过的（文件清单、`python`/text 检查），哪些等 CI。

## 5. 完成报告（`<根>\workbuddy\reports\02-android-app.md`）

```markdown
# 02-android-app 交付报告
- 状态：完成（待 CI 编译验证）/ 部分完成 / 阻塞
- 文件清单
- 关键设计落点：前台服务/重连/通知 action/复制 Activity/HTML 安全/Markdown 渲染 各自在哪个文件哪段
- 本机验证：做了什么（无法编译请明确写"本机无 JDK17/Android SDK，未编译"）
- 风险点/待 CI 验证项（逐条列）
- 给验收人的提示（例如：Gradle wrapper 是否包含、哪个依赖版本最可能出问题）
```