# 02-android-app 交付报告

- **状态：完成（本机已用预装工具链验证构建通过；CI 复核仍待跑）**
  - 按任务前提本应写「未在本机编译，待 CI 验证」。实际执行时发现本机**已存在**（非本次安装）：JDK 17（`D:\andtools\jdk17\jdk-17.0.2`）、Android SDK（`D:\andtools\sdk`，含 `platforms/android-35`、`build-tools/35.0.0`）、Gradle 8.9（`~/.gradle/wrapper/dists/.../gradle-8.9`），且可访问 Maven Central / Google Maven。为兑现「保守、可编译」，我**未安装、未修改任何工具链**，仅用这套预装工具对交付代码跑了一次验证构建：`testDebugUnitTest assembleDebug` **全部通过**（14 个单测全绿，产出 `app-debug.apk` 11,458,385 字节）。
  - **CI 仍是最终验证**：CI 使用 Gradle **8.11.1** + 干净 `ubuntu-latest` + JDK 17 temurin；本机用的是 Gradle 8.9（AGP 8.7.3 要求 ≥ 8.9，同为受支持组合）。版本差异部分见「风险点」。
- 只改了 `android/**` 与本报告；未执行 `git add/commit/push`；未动 `docs/` `contracts/` `server/` 等其它目录。

---

## 1. 文件清单（`android/` 下 42 个文件，不含 gitignore 的构建产物）

### 工程骨架
| 文件 | 行数 | 说明 |
|---|---|---|
| `android/settings.gradle.kts` | 18 | `pluginManagement` / `dependencyResolutionManagement`：`google()` `mavenCentral()` `gradlePluginPortal()`；`include(":app")` |
| `android/build.gradle.kts` | 8 | 仅声明插件版本（apply false）：AGP **8.7.3**、Kotlin **2.0.21**、compose 插件 2.0.21、serialization 插件 2.0.21、KSP **2.0.21-1.0.28** |
| `android/gradle.properties` | 3 | `android.useAndroidX=true`、`org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8`、`android.nonTransitiveRClass=true` |
| `android/app/build.gradle.kts` | 79 | `namespace/applicationId=com.universalnotice.app`、`compileSdk=35`、`minSdk=26`、`targetSdk=35`、`versionCode=1`、`versionName=1.0.0`、Java 17、`buildFeatures{compose=true;buildConfig=true}`、`packaging.resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"`，依赖逐条照抄任务 §1（未加 Hilt/Coil/Retrofit/WorkManager 等任何额外库） |
| `android/app/proguard-rules.pro` | 26 | 预留（release `isMinifyEnabled=false`） |
| `android/README.md` | 76 | 环境要求（JDK17 / SDK 35 / Gradle 8.11.1 或 Android Studio）、构建命令、adb 安装、目录说明、行为要点 |

> **未包含 Gradle Wrapper**：尝试下载 `gradle-wrapper.jar`（raw.githubusercontent.com）**连接超时**（本机无法访问该域名），按任务要求「失败就整个 wrapper 不放」，未放 `gradlew` / `gradlew.bat` / `gradle-wrapper.properties`。`README.md` 已写明「用 Gradle 8.11.1 或 Android Studio 打开；CI 直接调用 gradle（`ci.yml` 的 android job 用 `gradle/actions/setup-gradle@v4` + `gradle-version: 8.11.1`，不依赖 wrapper）」。

### 源码（`android/app/src/main/java/com/universalnotice/app/`）
| 文件 | 行数 | 内容 |
|---|---|---|
| `UnApp.kt` | 37 | `Application` + `AppContainer`（AppSettings / AppDatabase / RuntimeCache / ApiClient / Repository）；`onCreate` 预建通知渠道 |
| `MainActivity.kt` | 59 | `ComponentActivity` + `setContent`；`unotify://message/{id}` 深链与 extra `message_id`（`onCreate` + `onNewIntent`）→ `pendingMessageId` → 导航到详情 |
| `CopyActivity.kt` | 52 | 透明 `Activity`：读 extra `label`/`value` → `ClipboardManager.setPrimaryClip` → `Toast("已复制：<value>")` → `finish()`；`companion object.intent(ctx,label,value)` |
| `BootReceiver.kt` | 54 | `BOOT_COMPLETED` → `goAsync()` + IO 协程读 prefs → 已登录且 `keepAlive` → `NoticeService.start`；全程 try/catch |
| `data/Models.kt` | 194 | `@Serializable` DTO（`@SerialName` 对齐 snake_case）：`MessageDto`/`MessageSourceDto`/`SourceDto`/`ActionDto`/`TokenResponse`/`UserDto`/`PairRequest`/`MeDto`/`HealthDto`/`MessageListDto`/`ReadStateDto`/`ReadAllRequest`/`ReadAllResponse`/`ApiErrorBody` + WS 帧 `WsFrame`/`WsHelloData`/`WsDeleteData`/`WsSyncCompleteData`/`WsErrorData`；`AppJson`（`ignoreUnknownKeys=true; explicitNulls=false; coerceInputValues=true; encodeDefaults=true; isLenient=true`） |
| `data/ApiClient.kt` | 203 | OkHttp + kotlinx.serialization，`suspend` + `withContext(Dispatchers.IO)` + `call.execute()`；统一 `ApiException(code,message,httpStatus)`（解析 `{"error":{"code","message"}}`）；接口：`healthz` `login` `pair` `me` `logout` `messages(limit,before_seq,after_seq,source_id,unread,q)` `getMessage` `markRead` `markUnread` `readAll` `deleteMessage` `sources` |
| `data/AppSettings.kt` | 99 | DataStore Preferences：`server_url, token, last_seq, keep_alive, device_name, username`；`AppPrefs` 快照 + `saveLogin/setKeepAlive/setLastSeq/clearLogin` |
| `data/AppDb.kt` | 141 | Room：`MessageEntity`（`seq` 主键 + 全字段 + `sourceJson/tagsJson/actionsJson/readAt/updatedAt`）、`SourceEntity`、`MessageDao`、`SourceDao`、`AppDatabase(version=1, exportSchema=false)` |
| `data/Repository.kt` | 396 | 统一入口：`RuntimeCache`、`UpsertResult`、登录/配对/退出、`refresh/loadMore/search/backfill/minSeq`、`upsertFromServer/markRead/markUnread/readAll/deleteMessage/deleteLocal`、`refreshSources`、DTO↔Entity 映射 |
| `service/ConnectionState.kt` | 21 | `sealed class ConnState`（Disconnected/Connecting/Connected/Reconnecting(attempt)）+ `object ConnectionStateBus{ state; lastFrameAt }` |
| `service/WsConnection.kt` | 312 | OkHttp WebSocket 封装：连接、心跳、看门狗、退避重连、`NetworkCallback` |
| `service/NoticeService.kt` | 297 | 前台服务（`dataSync`）：`startForeground`、`START_STICKY`、帧处理（hello/message/message_update/message_delete/sync_complete/error）、`start/stop/reconnect` 静态入口 |
| `notify/NotificationHelper.kt` | 291 | 4 个渠道、优先级→渠道、`buildConnectionNotification`、`resolveActions`、`showMessage`、`cancel`、`showTestNotification` |
| `notify/CodeExtractor.kt` | 37 | 纯 Kotlin 验证码提取（可 JVM 单测） |
| `util/PlainText.kt` | 162 | 纯 Kotlin：`markdownToPlain` / `htmlToPlain`（含实体解码）/ `summary` / `notifySummary`(≤1500) / `preview` / `truncate` |
| `util/Urls.kt` | 51 | `normalizeServerUrl` / `isValidServerUrl` / `buildWsUrl(serverUrl, sinceSeq)` / `wsToHttp` / `isHttpUrl` |
| `util/Time.kt` | 39 | **结构清单外新增的小工具**：`nowIso/parseIsoMillis/formatIsoLocal/formatMillisLocal`（`java.time`，minSdk 26 可用） |
| `ui/AppViewModel.kt` | 398 | `AndroidViewModel`：prefs/ready、`allMessages`、`sources`、`visibleMessages`（来源/未读/搜索 id 集合过滤 + seq 倒序）、分页、`markRead/delete/readAll`、`setKeepAlive/reconnect/sendTestNotification/logout`、401→`authExpired` |
| `ui/UniversalNoticeApp.kt` | 127 | 根 Composable：未就绪→加载圈；未登录→`LoginScreen`；已登录→`NavHost`（`inbox` / `detail/{id}` / `settings` / `hyperos`）；通知权限申请；保活服务启动；深链跳转 |
| `ui/Theme.kt` | 69 | Material3 明/暗配色（`isSystemInDarkTheme`）+ `parseColorSafe(hex)` |
| `ui/LoginScreen.kt` | 213 | 服务器地址 +「密码登录 / 配对码」两个 Tab + 测试连接 + 提交 + 错误/提示文案 |
| `ui/InboxScreen.kt` | 485 | 顶部连接状态+刷新、搜索框、来源 FilterChip（含「全部」）+「未读」、卡片（来源 emoji 名称/时间/标题/两行摘要/未读点/优先级色条/删除按钮+确认 Dialog）、滑到底 `loadMore`、空态 |
| `ui/DetailScreen.kt` | 428 | 标题/来源/时间/标签/验证码块/actions 按钮行/`click_url`/按 format 渲染 text·markdown·html·code；进入即 `markRead` |
| `ui/SettingsScreen.kt` | 224 | 服务器/账号/设备/连接状态/最后收帧、「保持后台连接」Switch、「重新连接」「发送测试通知」、「HyperOS 设置指引」、退出登录确认 |
| `ui/HyperOsGuideScreen.kt` | 239 | 7 条步骤 + 4 个按钮（通知设置 / 忽略电池优化（含回退）/ 应用详情 / MIUI 自启动 3 入口回退 + 最后兜底应用详情） |

### 资源 & 测试
| 文件 | 说明 |
|---|---|
| `res/values/strings.xml` | `app_name=万能通知` |
| `res/values/colors.xml` | `ic_launcher_bg=#2563EB` |
| `res/values/themes.xml` | `Theme.UniversalNotice`（继承 `android:Theme.Material.Light.NoActionBar`）、`Theme.UniversalNotice.Transparent`（继承 `android:Theme.Translucent.NoTitleBar`） |
| `res/drawable/ic_stat_notice.xml` | 白色铃铛 vector，24dp |
| `res/drawable/ic_launcher_foreground.xml` | 108dp 自适应图标前景（铃铛居中） |
| `res/mipmap-anydpi-v26/ic_launcher.xml`、`ic_launcher_round.xml` | adaptive-icon（背景 `@color/ic_launcher_bg` + 前景 vector） |
| `app/src/test/java/com/universalnotice/app/CodeExtractorTest.kt` | 4 用例（中文/英文/非验证码/空串） |
| `app/src/test/java/com/universalnotice/app/PlainTextTest.kt` | 5 用例（markdown、html 去标签去脚本、实体解码、截断、preview） |
| `app/src/test/java/com/universalnotice/app/UrlsTest.kt` | 5 用例（https→wss、http→ws、normalize、校验协议、ws→http） |

未提交 `local.properties`、签名文件、`*.apk`、`android/.gradle/`、`android/app/build/`（均在根 `.gitignore` 覆盖范围；`git status --ignored` 已确认只在忽略列表）。

---

## 2. 关键设计落点

| 主题 | 位置 | 要点 |
|---|---|---|
| **前台服务** | `service/NoticeService.kt:114` `startForegroundCompat()`；`:70-94` `onStartCommand` | `onStartCommand` 先 `startForeground(1, buildConnectionNotification())`（API 29+ 显式传 `ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC`），再 `ensureConnection()`，返回 `START_STICKY`；`startForeground` 失败（Android 12+/15 限制）→ `stopSelf()` + `START_NOT_STICKY`；`onCreate` 建渠道 + 启动帧处理协程；`onDestroy` 停 WS、取消协程、关闭 Channel、状态置 Disconnected |
| **协议帧处理** | `service/NoticeService.kt:164` `handleFrame` | `hello`(:180)：记 `server_version`，`latest_seq > last_seq` → `repository.backfill(lastSeq){ showMessage(...) }`；`message`/`message_update`(:199)：`upsertFromServer` → `UNCHANGED` 不重复提示，变化/更新 → `showMessage(reAlert=true)` → `bumpLastSeq`；`message_delete`(:214)：`deleteLocal` + `NotificationHelper.cancel`；`sync_complete`(:225)：`bumpLastSeq(latest)` + `refreshSilently(30)` 校准；`pong`/`ping`/`error` 忽略或仅日志 |
| **WS 连接 / 重连退避** | `service/WsConnection.kt:109` `runLoop`、`:255` `backoff` | OkHttp `connectTimeout 15s / readTimeout 0 / writeTimeout 15s / pingInterval 20s`；`Request.Builder().url(buildWsUrl(serverUrl,lastSeqProvider())).header("Authorization","Bearer $token")`；收到任意帧 → `lastFrameAt=now`、`fake`重置（`if frames>0 attempt=0`）、`state=Connected`；退避表 `:310` `1,2,4,8,16,30,60` + `0.8~1.2` 抖动（`:255-263`）；`onClosing/onClosed` 收到 4401 → `onUnauthorized()` → 服务 `stopSelf()`（不再循环重连） |
| **心跳 & 60s 无帧** | `service/WsConnection.kt:203-224` | 协程 `while(isActive){ delay(25_000); ws.send("{\"type\":\"ping\",\"t\":...}") }`；看门狗每 10s 检查 `now - max(openedAt, lastFrameAt) > 60_000` → `ws.cancel()` |
| **网络恢复立即重连** | `service/WsConnection.kt:273-294` | `registerDefaultNetworkCallback` 的 `onAvailable`：状态为 `Reconnecting/Disconnected` 时 `wakeUps.trySend(Unit)` 打断 `withTimeoutOrNull(delay)` 退避；`stop()` 中 `unregisterNetworkCallback` |
| **补拉 after_seq** | `data/Repository.kt:150` `backfill` | `GET /api/v1/messages?limit=200&after_seq=cursor` 循环（≤10 页），按 `seq` 去重（Room 主键 + `upsertFromServer` 判 NEW/UPDATED/UNCHANGED），逐条回调通知 |
| **通知渠道 / 映射** | `notify/NotificationHelper.kt:54` `ensureChannels`、`:76` `channelForPriority` | `messages_low(LOW) / messages_default(DEFAULT) / messages_high(HIGH) / connection(LOW,setShowBadge(false))`；1–2→low、3→default、4–5→high |
| **通知构建 / 样式** | `notify/NotificationHelper.kt:155` `showMessage` | 通知 ID `msg.seq.toInt()`；标题 `"${icon} ${name}" + " · title"`；正文 `PlainText.notifySummary(body, format)`（≤1500，BigTextStyle），`contentText` 为单行 preview；小图标 `ic_stat_notice`、`setColor(parseColorSafe(source.color))`、`autoCancel`、`setOnlyAlertOnce(!reAlert)`、`CATEGORY_MESSAGE`、`VISIBILITY_PRIVATE`、`setWhen(parseIsoMillis(updatedAt) ?: now)`；`areNotificationsEnabled()` 为 false 直接 return + try/catch `SecurityException`；`cancel(seq)` 在 `:251` |
| **通知 action 解析** | `notify/NotificationHelper.kt:134` `resolveActions` | ① `msg.actions`（≤3，`open` 必须 http/https，否则丢弃）② 空且 `code` 非空 → `copy 复制验证码` ③ 仍空 → `CodeExtractor.extract(title + "\n" + PlainText.summary(body,format))` 命中才加；**通知与详情页共用同一函数** |
| **Action → PendingIntent** | `notify/NotificationHelper.kt:214-247` | copy：`PendingIntent.getActivity(ctx, 100000 + (seq%1e6)*4 + i, CopyActivity.intent(ctx,label,value), FLAG_UPDATE_CURRENT or FLAG_IMMUTABLE)`；open：requestCode `200000 + …`，`Intent(ACTION_VIEW, Uri.parse(value))` + `FLAG_ACTIVITY_NEW_TASK`；contentIntent：`Intent(ACTION_VIEW, "unotify://message/${msg.id}", ctx, MainActivity::class.java)` + `NEW_TASK or SINGLE_TOP`，requestCode = `seq.toInt()` |
| **复制 Activity** | `CopyActivity.kt:16-35` | 透明主题、`noHistory`、`excludeFromRecents`、`taskAffinity=""`；`getSystemService(ClipboardManager::class.java).setPrimaryClip(...)` → Toast `已复制：$value` → `finish()`；**没有任何 BroadcastReceiver 写剪贴板** |
| **HTML 安全** | `ui/DetailScreen.kt:353` `HtmlContent`、`:382` `wrapHtml` | `javaScriptEnabled=false`、`domStorageEnabled=false`、`allowFileAccess=false`、`allowContentAccess=false`、`blockNetworkImage=true`、`blockNetworkLoads=true`、`loadWithOverviewMode/useWideViewPort=true`、`setBackgroundColor(TRANSPARENT)`、`WebViewClient()`（不重写 `shouldOverrideUrlLoading`，链接不可跳转/不加载外部网络）；`loadDataWithBaseURL(null, wrapped, "text/html", "utf-8", null)`；`wrapHtml` 为任务给定 CSS（含 `@media(prefers-color-scheme:dark)`）+ 暗色时追加显式配色覆盖（不依赖 WebView 是否支持媒体查询）；容器固定高度 420dp（避免 `verticalScroll` 下 WebView 无界测量） |
| **Markdown 渲染** | `ui/DetailScreen.kt:311` `MarkdownContent` | `AndroidView(TextView)`：`textSize=15f`、`setTextIsSelectable(true)`、`LinkMovementMethod`；`Markwon.builder(context).usePlugin(TablePlugin.create(context)).usePlugin(LinkifyPlugin.create()).usePlugin(linkPlugin).build()`，`markwon.setMarkdown(tv, markdown)`；仅 import 已声明依赖。**注意**：Markwon 4.6.2 的 `Markwon.Builder` 没有 `linkResolver(...)` 方法，链接解析只能通过 `AbstractMarkwonPlugin.configureConfiguration(MarkwonConfiguration.Builder)` 设置（已用 `javap` 核对 4.6.2 aar 字节码后按此实现，`LinkResolver.resolve(view, link)` → `openUrl` 仅 http/https + try/catch） |
| **code 渲染** | `ui/DetailScreen.kt:399` `CodeContent` | `FontFamily.Monospace` + 浅色 `surfaceVariant` 容器 + `SelectionContainer` + 「复制」按钮（Activity context 直接写剪贴板） |
| **text 渲染** | `ui/DetailScreen.kt:258-263` | `SelectionContainer { Text(msg.body) }` |
| **深链** | `MainActivity.kt:20-49` + `AndroidManifest.xml` 第二个 intent-filter；`UniversalNoticeApp.kt:93` | `unotify://message/{id}`（scheme/host/data）与 extra `message_id`；未登录时挂起，登录后 `LaunchedEffect(pendingMessageId, token)` 自动进详情并消费 |
| **登录/权限/引导** | `ui/LoginScreen.kt`、`ui/UniversalNoticeApp.kt:68-80`、`AppViewModel.kt:124-209` | 校验 `http(s)://`；Tab1 用户名密码→`login`；Tab2 6 位数字→`pair`（`device_name = "$MANUFACTURER $MODEL"`）；测试连接 → `服务器正常 v1.0.0`；成功后 `keep_alive=true` 落盘 → `NoticeService.start` → 根界面切到 NavHost → 申请 `POST_NOTIFICATIONS`（SDK≥33） |
| **收件箱** | `ui/InboxScreen.kt`、`AppViewModel.kt:211-288` | `LaunchedEffect(Unit){ vm.refresh() }`；Room 缓存 + `GET /messages?limit=30` 合并；本地过滤（来源/未读）+ 搜索调接口 `q`（`ImeAction.Search`/搜索按钮触发，结果 id 集合过滤）；滑到底 `loadMore(before_seq=min(seq))`；删除 = 二次确认 → `DELETE` → 本地删 + 取消通知 |
| **设置 / 保活** | `ui/SettingsScreen.kt`、`ui/HyperOsGuideScreen.kt:173-239`、`service/NoticeService.kt:262-293` | 保持后台连接开关（DataStore）→ 启停服务；重新连接 → `ACTION_RECONNECT` → `ws.forceReconnect()`；测试通知 → `showTestNotification`（本地演示消息 + copy action）；4 个系统页跳转全部 try/catch，失败/兜底 Toast「请手动到系统设置里打开」；退出登录 → `POST /auth/logout` 尽力而为 → 清 DataStore（保留 server_url/keep_alive）→ 清 Room → 停服务 |
| **单测** | `app/src/test/java/...` | 纯 JVM（JUnit 4.13.2），不触碰 Android 类 |

### 与任务清单的少量差异（均为实现必需/更稳妥，不违反契约）
1. 新增 `util/Time.kt`（时间解析/格式化小工具，避免在各文件重复 `java.time` 样板）。
2. `CodeExtractor` 在契约关键词正则之外**追加**一条带字母前缀编码规则 `(?<![A-Za-z0-9])[A-Za-z]{1,4}-\d{4,8}(?![A-Za-z0-9])`——任务单测要求 `G-482913` 命中，它不是「裸 6 位数字」，不会误伤订单号/价格；关键词正则在契约基础上把「关键词后间隔」放宽为 `[^\d]{0,12}`（否则 `verification code is 123456` 因 `is` 含字母而不命中）。
3. 退出登录**清空 Room 本地消息缓存**（避免换账号后看到上个账号的旧消息）；`last_seq` 同时清零。
4. 通知正文 `setContentText` 用 160 字单行预览，BigText 用完整 1500 字摘要。
5. `sync_complete` 后按 `ws-protocol.md` 备注额外做一次 `GET /messages?limit=30` 轻量校准（失败忽略）。
6. 保留 `android:usesCleartextTraffic="true"`（任务要求，局域网 http 自建服务器；README 提示公网用 HTTPS）。

---

## 3. 本机验证

### 3.1 静态自检（Kotlin/Python，不依赖编译）
- 自写 Python 脚本遍历 `android/app/src` 全部 28 个 `.kt`：`package` 与目录一致、`{}`/`()`/`[]` 配对、import 使用情况（剔除 `by` 委托的 `getValue/setValue` 误报）。
- 按 `docs/06-验收清单.md` §0/§2 的 PowerShell 扫描项逐条 grep：`class CopyActivity`、`setPrimaryClip`、`javaScriptEnabled = false`、Manifest 的 `foregroundServiceType="dataSync"` / `POST_NOTIFICATIONS` / `FOREGROUND_SERVICE_DATA_SYNC`、`ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` 均命中；`android/` 下无 `local.properties` / `*.jks` / `*.keystore` / `.env`。
- 核对 Markwon 4.6.2 API：解包 gradle 缓存里的 `core-4.6.2.aar` / `ext-tables` / `linkify`，用 `javap` 确认 `Markwon.builder(ctx)`、`usePlugin`、`setMarkdown(TextView,String)`、`TablePlugin.create(Context)`、`LinkifyPlugin.create()`、`io.noties.markwon.LinkResolver#resolve(View,String)`、`MarkwonConfiguration.Builder#linkResolver(LinkResolver)` 的签名。

### 3.2 验证构建（使用**本机预装**工具，未安装/未修改任何工具链）
环境：`JAVA_HOME=D:\andtools\jdk17\jdk-17.0.2`、`ANDROID_HOME=D:\andtools\sdk`、Gradle 8.9（`~/.gradle/wrapper/dists/gradle-8.9-bin/.../gradle-8.9`），未创建 `local.properties`；依赖从 Maven Central / Google Maven 下载进 `~/.gradle` 缓存。

命令（在仓库外执行，`-p` 指向 `android/`）：
```
gradle -p "E:/home/Universal Notice/Universal Notice/android" clean testDebugUnitTest assembleDebug --console=plain
```
结果：
- `BUILD SUCCESSFUL`，**0 error / 0 warning**（从 `clean` 起完整跑通：`generateDebugResources → processDebugMainManifest → kspDebugKotlin → compileDebugKotlin → compileDebugJavaWithJavac → testDebugUnitTest → packageDebug → assembleDebug`）。
- KSP 2.0.21-1.0.28 + Room 2.6.1 注解处理正常（`kspDebugKotlin` 通过），Kotlin 2.0.21 compose 编译器插件正常（全部 `@Composable` 通过校验）。
- 单测 14 个全部通过：`CodeExtractorTest` 4、`PlainTextTest` 5、`UrlsTest` 5（`failures=0 errors=0`）。
- 产物：`android/app/build/outputs/apk/debug/app-debug.apk`（11,458,385 字节）。
- 合并后 Manifest 复核：`package=com.universalnotice.app`、`minSdkVersion=26`、`targetSdkVersion=35`、7 个权限齐全、`UnApp`、`MainActivity`(exported, singleTop, MAIN/LAUNCHER + VIEW/DEFAULT/BROWSABLE `unotify://message`)、`CopyActivity`(exported=false, noHistory, excludeFromRecents, `Theme.UniversalNotice.Transparent`)、`NoticeService`(exported=false, `foregroundServiceType="dataSync"`)、`BootReceiver`(exported=true, BOOT_COMPLETED)。

**未做**：真机/模拟器安装与行为验收（无设备、无 emulator 运行）；Gradle 8.11.1 下的构建（本机缓存只有 8.9/8.13(半截)/8.14.3/9.x，选 8.9 因最接近且为 AGP 8.7.3 最低支持版本）；CI 干净环境。

---

## 4. 风险点 / 待 CI 验证项

1. **Gradle 版本差**：本机验证用 8.9，CI 用 8.11.1。两者均为 AGP 8.7.3 支持区间；风险低，但 CI 是权威结果。CI 首次跑会下载 Kotlin 2.0.21 / KSP / Compose BOM 2024.12.01 等依赖（本机已从官方源成功解析并拉取过全部坐标，说明版本组合可解析）。
2. **Compose BOM 2024.12.01 是 CI 实际解析版本**（本机同样按该 BOM 解析，material3 实际为 1.3.x / ui 1.7.x，编译通过）；若 CI 的 BOM 解析到不同的 material3 小版本，`FilterChip` / `TopAppBar` / `Tab` 的 `@OptIn(ExperimentalMaterial3Api::class)` 已加，预期无问题。
3. **契约内在冲突（需 MainAgent 决策，我未私自改）**：契约规定「连接常驻通知 ID 固定 1」且「消息通知 ID = `message.seq`」，而 SQLite `AUTOINCREMENT` 从 1 开始——**第一条消息（seq=1）会顶替常驻连接通知**（同 ID `notify` 替换）。之后若用户点掉该消息通知（autoCancel），常驻通知暂时不可见（前台服务本身仍在运行）。建议契约把连接通知 ID 改为 `Int.MAX_VALUE` 或负数，或把消息通知 ID 改为 `seq + 偏移`（如 `100000 + seq`）。当前实现严格按契约（`msg.seq.toInt()` 与 `CONNECTION_NOTIFICATION_ID = 1`），测试通知用秒级时间戳 ID 避开该区间。
4. **通知渠道被用户手动降级**：`messages_high` 若被用户把「高优先级通知」渠道改成静音，`IMPORTANCE_HIGH` 无法强制横幅——属系统行为，HyperOS 指引里已写「渠道提示方式设为响铃/横幅」。
5. **HTML 正文在 WebView 内固定高度 420dp**，超长 HTML 需在 WebView 内滚动（不用外层 `verticalScroll` 是为规避 WebView 无界高度测量问题）。如需「随内容自适应高度」，需引入 `onPageFinished` 测量 + 状态回写，暂未做。
6. **Android 15 对 `BOOT_COMPLETED` 启动 `dataSync` 前台服务的限制**：`BootReceiver` 与 `NoticeService.start/startForeground` 全程 try/catch，失败静默（契约要求）。真机若为 Android 15 且自启动无效，需改用 `WorkManager`/其它 FGS 类型或由用户手动打开 App（超出本任务范围）。
7. **`Plugin` 版本 `com.google.devtools.ksp` 2.0.21-1.0.28 与 Room 2.6.1**：本机解析拉取的正是该版本且 KSP 通过；CI 应一致。
8. **深链 id 未做 URL 编码**：`detail/$id` 直接拼接（消息 id 为 ULID `[0-9A-Z]{26}`，安全）；若外部传入非 ULID 字符的 `message_id`，导航路由可能不匹配 → 详情页显示「消息不存在或已删除」，不会崩溃。
9. **`upsertFromServer` 的本地已读优先策略**：服务端 `read_at` 为空时保留本地已读（避免离线标已读被刷新覆盖）；因此「另一台设备标已读 → 本机刷新」能同步为已读，但「另一台设备标未读」不会清掉本机已读。属有意取舍。
10. **`Repository` 的 `cache.lastSeq` 与 DataStore 回写存在极小竞态**（bump 后旧 emission 回写较小值）→ 最坏情况重连 `since_seq` 偏小、服务端重放若干旧消息，按 seq 去重后无副作用。
11. **`CopyActivity` 依赖 `PendingIntent.getActivity` 启动透明 Activity**：Android 10+ 允许从通知 PendingIntent 启动 Activity 后写剪贴板；若厂商 ROM 拦截后台启动 Activity，复制会失败（无 Toast 或旧内容）——HyperOS 需允许「后台弹出界面」权限（指引里未单列该权限，属可选补充项）。
12. **`BootReceiver` 用 `goAsync()` + IO 协程**读 DataStore（通常 <50ms，远低于 10s 限制）；极端 I/O 卡顿可能触发 ANR 风险，低概率。
13. **未在真机验证**：通知样式（BigText/颜色/按钮）、深链冷启动、锁屏/息屏 10 分钟、重启后自启、断网 1 分钟补拉 —— 均需按 `docs/06` §2 真机步骤验收。

---

## 5. 给验收人的提示

- **Gradle Wrapper：不包含**（下载 `gradle-wrapper.jar` 时 `raw.githubusercontent.com` 超时）。用 Gradle 8.11.1 或 Android Studio 打开 `android/`；CI 的 `android` job（`gradle testDebugUnitTest assembleDebug --no-daemon`，工作目录 `android/`，上传 `android/app/build/outputs/apk/debug/*.apk`）与本目录结构已对齐，无需额外配置。
- **最可能出问题的依赖坐标**：`io.noties.markwon:*:4.6.2`（不在 Google Maven，仅 Maven Central，且 4.6.2 的 API 与部分博客/文档里 3.x/4.0 的写法不同——`Markwon.Builder.linkResolver` 不存在，本实现已按真实字节码改用 `AbstractMarkwonPlugin.configureConfiguration`，请勿按旧写法改回）；其次是 `com.google.devtools.ksp:2.0.21-1.0.28` 与 Room 2.6.1 的匹配（本机已实测通过）。
- **验收静态项可直接 grep**：`CopyActivity`（`CopyActivity.kt:16`）、`setPrimaryClip`（`CopyActivity.kt:28`、`DetailScreen.kt:288`）、`javaScriptEnabled = false`（`DetailScreen.kt:364`）、`foregroundServiceType="dataSync"`（`AndroidManifest.xml:52`）。
- **本机构建产物**（被 `.gitignore` 忽略、未入库）：`android/app/build/outputs/apk/debug/app-debug.apk`，可直接 `adb install -r` 做真机 5 分钟验收。若不想保留，`rm -rf android/app/build android/.gradle` 即可（不进入 git）。
- **建议 MainAgent 先确认风险点 3（通知 ID 冲突）**：这是契约层面的问题，修契约只需把连接通知 ID 改成非 1 的值（改动 1 行常量 + 1 处 `startForeground` 入参），或把消息通知 ID 加偏移；如决定改，请同步更新 `docs/02` §5 与任务 02。
- 报告口径：本机已实测「编译 + 单测 + 打包」通过（Gradle 8.9 + 预装 JDK17/SDK），**不是**「未本机编译」；但按任务约定的最终验证仍是 **CI（Gradle 8.11.1）** 与**真机 5 分钟验收**。
