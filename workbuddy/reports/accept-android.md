# 02 · Android App 交付验收报告（accept-android）

- **验收结论：修复后通过**（本机 clean 构建 + 24 个单元测试全绿；APK 已产出）
- 验收范围：`android/`（Kotlin 2.0.21 + Jetpack Compose + Room + OkHttp），对照 `docs/06-验收清单.md` §2、`docs/02-架构与接口契约.md` §5、`contracts/ws-protocol.md` §3、`workbuddy/tasks/02-android-app.md`。
- 执行环境：Windows 本机，PowerShell；JDK 17.0.2（`D:\andtools\jdk17\jdk-17.0.2`）、Android SDK（`D:\andtools\sdk`，platforms/android-35、build-tools/35.0.0）、Gradle 8.9（本地缓存）。未安装/修改任何工具链；未改动 `server/ console/ sdk/ connectors/ deploy/ demo/ e2e/ contracts/ docs/ workbuddy/tasks/`；未执行 `git add/commit/push`。

---

## 1. 必修复项修改说明

### 1.1 常驻连接通知 ID 与消息 seq 冲突（关键 bug，已修复）

**问题**：原实现常驻前台服务通知 ID 固定为 `1`（`NotificationHelper.CONNECTION_NOTIFICATION_ID = 1`），而消息通知 ID 使用 `message.seq.toInt()`，SQLite `AUTOINCREMENT` 从 1 开始。第一条消息（seq=1）会在通知栏顶替常驻连接通知（同 ID `notify` 互相替换）；若该消息被用户点掉（autoCancel），常驻通知暂时不可见。

**修改前**
- `notify/NotificationHelper.kt`：`const val CONNECTION_NOTIFICATION_ID = 1`；`NoticeService.startForegroundCompat()` 以该 ID 启动前台服务。

**修改后**
- 新增纯 Kotlin 分配规则对象 `util/NotifyIds.kt`：
  - `CONNECTION_NOTIFICATION_ID = 0x7F0F0001`（2131308033，高位固定值），落在自增 seq 区间之外；代码注释说明：消息通知 ID = `msg.seq.toInt()`，常驻通知必须取高位保留值，避免第一条消息顶替常驻通知。
- `NotificationHelper.kt`：`CONNECTION_NOTIFICATION_ID` 改为引用 `NotifyIds.CONNECTION_NOTIFICATION_ID`；`NoticeService.startForegroundCompat()` 两处 `startForeground(...)` 入参随之使用新常量（行为不变，仅 ID 改变）。
- 选取理由：取正整数高位常量（而非负值），避免个别 ROM/通知渠道对负 ID 的兼容问题；该值远高于现实可达的消息 seq，也不会与测试通知的秒级时间戳 seq（约 1.76e9）冲突。

### 1.2 PendingIntent requestCode 冲突风险（已排查并修复）

**排查结论**：
- 原实现连接常驻通知的两个 PendingIntent 固定 requestCode = `0`（打开）/ `1`（断开）；消息深链 PendingIntent requestCode = `seq`；复制动作 `100000 + seq%1_000_000*4 + index`；打开链接 `200000 + seq%1_000_000 + index`。
- 风险点：
  1. 复制/打开动作按 `seq % 1_000_000` 取模，两条相隔 100 万 seq 的消息会拿到相同 requestCode；配合 `FLAG_UPDATE_CURRENT`，后一条通知的 extras（label/value）会覆盖前一条，旧通知按钮可能复制/打开到新值。
  2. 连接常驻通知固定 requestCode `0/1` 与消息动作区间存在潜在交叉。
- `message_delete` 取消通知、`message_update` 同 ID 重发：均按 `seq` 定位通知，与消息通知 ID 一致，无 ID 冲突（见 1.3）。

**修改后**（`util/NotifyIds.kt` + `NotificationHelper.kt`）：
- 连接常驻通知：`CONNECTION_PENDING_OPEN = 300_000_001`、`CONNECTION_PENDING_STOP = 300_000_002`，独立于消息动作区间。
- 消息深链：`contentRequestCode(seq) = seqSlot(seq, 0)`。
- 复制动作：`copyRequestCode(seq, index) = 1_000_000_000 + seqSlot(seq, index)`。
- 打开链接：`openRequestCode(seq, index) = 1_500_000_000 + seqSlot(seq, index)`。
- `seqSlot` 由完整 Long seq 做 26 位哈希（`(seq xor (seq ushr 16)) & 0x3FFF_FFFF`），不再取模；copy / open / content 三段前缀区间互不相交（copy ≤ 1,268,435,455；open ≥ 1,500,000,000；content ≤ 268,435,455）。
- 新增 `NotifyIdsTest`（5 个用例）校验：连接 ID 不与常规 seq 撞号、同消息各动作 requestCode 互不相同、copy/open 区间不相交、连接 PendingIntent 不与消息动作撞号、同 seq 派生值稳定。

### 1.3 message_delete / message_update 复核

- `message_delete`：`NoticeService.handleFrame` → `repository.deleteLocal(id, seq)` → `NotificationHelper.cancel(seq)`，`cancel` 以 `seq.toInt()` 取消通知，与 `showMessage` 的通知 ID 一致，**无冲突**。
- `message_update`：复用同一通知 ID（`seq`）重发；`setOnlyAlertOnce(!reAlert)`，内容变化（UPDATED）或 update 帧才重新提示，**符合契约**。
- 复制动作落地：`PendingIntent.getActivity` → 透明 `CopyActivity`（`excludeFromRecents`、`noHistory`、`taskAffinity=""`），`ClipboardManager.setPrimaryClip` + Toast「已复制：<value>」后 `finish()`；全工程无任何 BroadcastReceiver 写剪贴板。

### 1.4 WS 4401 会话处理（加固，已修复）

**原实现**：收到 close 4401（token 无效/停用）→ 仅 `stopSelf()`，本地会话（DataStore + Room）保留，UI 仍显示已登录但处于断开状态。

**修改后**（`service/NoticeService.kt` 的 `onUnauthorized` 回调）：先 `repository.logout()`（尽力而为，清 DataStore 登录信息与 Room 缓存），再 `stopSelf()`；ViewModel 观察 prefs 流自动回到登录页。REST 401 路径不变（`AppViewModel.handleError` → `authExpired`，提示重新登录）。

### 1.5 退避策略抽取为可单测的纯 Kotlin（配套测试加固）

- 原退避表内联在 `WsConnection`；抽取为 `util/ReconnectPolicy.kt`：`baseDelayMs(attempt)`（1,2,4,8,16,30,60s，封顶 60s，非法 attempt 夹紧）、`jitterMs(base, random)`（±20%，下限 200ms）。`WsConnection.backoff()` 改为调用该策略。
- 新增 `ReconnectPolicyTest`（5 个用例）校验退避序列、60s 封顶、非法输入夹紧、抖动区间、200ms 下限。

---

## 2. 逐项检查表（对照 docs/06 §2、docs/02 §5、ws-protocol §3）

| # | 验收项 | 源码位置 / 证据 | 结果 | 备注 |
|---|---|---|---|---|
| 1 | 包名/应用名 `com.universalnotice.app` / 万能通知 | `app/build.gradle.kts`（namespace/applicationId）、`res/values/strings.xml` | PASS | versionCode=1 / versionName=1.0.0 |
| 2 | 深链 `unotify://message/{id}` + extra `message_id` | `MainActivity.kt:20-54`；`AndroidManifest.xml:31-38`（VIEW/DEFAULT/BROWSABLE，host=message，scheme=unotify）；`UniversalNoticeApp.kt:93-99` | PASS | `onCreate` + `onNewIntent` 都处理；未登录时挂起，登录后跳转 |
| 3 | 两种登录方式：用户名密码 / 6 位配对码 | `LoginScreen.kt:100-182`；`AppViewModel.kt:146-187`；`ApiClient.kt:45-58`；`Models.kt:49-58` | PASS | 配对码限 6 位数字；device_name = `Build.MANUFACTURER Build.MODEL`（`AppViewModel.kt:204-209`） |
| 4 | 服务器地址校验 + WS 地址派生（https→wss / http→ws，`/api/v1/ws?since_seq=N`） | `util/Urls.kt:7-37`；`UrlsTest.kt`（5 用例） | PASS | 非法协议拒绝；`buildWsUrl` 纯函数可测 |
| 5 | Token 存 DataStore Preferences | `data/AppSettings.kt:19-99`（server_url/token/last_seq/keep_alive/device_name/username） | PASS | 未用明文落库；退出登录清 token/username/last_seq/device_name |
| 6 | 401 / 4401 处理 | REST 401：`AppViewModel.kt:381-388`（`authExpired`）；WS 4401：`WsConnection.kt:152-164,188-195,238-245`；`NoticeService.kt:152-164`（清会话 + 停服务） | PASS | 4401 不再循环重连；401 提示重新登录 |
| 7 | 前台服务 `foregroundServiceType=dataSync` + 权限 | `AndroidManifest.xml:7-8,49-52`；合并后 Manifest 复核（`FOREGROUND_SERVICE` / `FOREGROUND_SERVICE_DATA_SYNC` 已声明） | PASS | 服务 `exported=false` |
| 8 | 前台通知渠道 `connection`（LOW，无声）+ START_STICKY | `NotificationHelper.kt:72-75`；`NoticeService.kt:68-94,114-125` | PASS | `setOngoing(true)`、`setSilent(true)`、`PRIORITY_LOW`、`setShowBadge(false)`；`START_STICKY`；startForeground 失败 → stopSelf + START_NOT_STICKY |
| 9 | BOOT_COMPLETED 自启，整体 try/catch | `BootReceiver.kt:19-49`；`AndroidManifest.xml:54-60`；权限 `RECEIVE_BOOT_COMPLETED`（manifest:9） | PASS | `goAsync()` + IO 协程；已登录且 keepAlive 才启动；Android 15+ 限制静默失败 |
| 10 | OkHttp WebSocket 连接 + Authorization 头 | `WsConnection.kt:45-50,119-121` | PASS | connectTimeout 15s / readTimeout 0 / writeTimeout 15s / pingInterval 20s |
| 11 | 重连退避 1→2→4→8→16→30→60s ±20% 抖动 | `util/ReconnectPolicy.kt:14-28`；`WsConnection.kt:255-263`；`ReconnectPolicyTest.kt` | PASS | 收到任意帧重置（`frameCount>0` → `attempt=0`，`WsConnection.kt:247`） |
| 12 | NetworkCallback 网络恢复立即重连 | `WsConnection.kt:273-294` | PASS | `onAvailable` 打断退避等待（`wakeUps`）；`stop()` 反注册 |
| 13 | 应用层心跳 20–25s | `WsConnection.kt:203-211`（25s 发 `{"type":"ping","t":...}`） | PASS | 协议层 OkHttp pingInterval 20s |
| 14 | 60s 无帧判死链 | `WsConnection.kt:213-226`（看门狗 10s tick，`IDLE_TIMEOUT_MS=60_000`） | PASS | 超时 `ws.cancel()` 触发重连 |
| 15 | hello 后 `latest_seq > last_seq` 补拉 `GET /messages?after_seq=` | `NoticeService.kt:180-197`；`Repository.kt:155-182`；`ApiClient.kt:71-88` | PASS | 每页 200、≤10 页；按 seq 去重；`sync_complete` 后轻量刷新校准（`NoticeService.kt:225-241`） |
| 16 | 回放按 seq 去重 | `Repository.kt:193-211`（Room `seq` 主键 + `upsertFromServer` 判 NEW/UPDATED/UNCHANGED） | PASS | 去重逻辑在 Room/Repository 层，依赖 Android 框架，未做 JVM 单测（见 §5 风险） |
| 17 | 通知渠道 4 个 + priority→channel 映射 | `NotificationHelper.kt:59-85`：`messages_low`(LOW)/`messages_default`(DEFAULT)/`messages_high`(HIGH)/`connection`(LOW)；1–2→low、3→default、4–5→high | PASS | 渠道名：低优先级通知/普通通知/高优先级通知/连接状态 |
| 18 | 通知标题 `[emoji] 来源名 · title` | `NotificationHelper.kt:170-173` | PASS | 标题为空时省略 ` · title` |
| 19 | BigText 纯文本摘要（MD 去标记、HTML 去标签、≤1500 字） | `NotificationHelper.kt:175,208`；`util/PlainText.kt:57-65,69-162`；`PlainTextTest.kt` | PASS | `notifySummary` 截断 1500；单行 preview ≤160 |
| 20 | 小图标 / 着色 / autoCancel / 分类 / 可见性 | `NotificationHelper.kt:204-213`：`setSmallIcon(ic_stat_notice)`、`setColor(parseColorSafe(source.color))`、`setAutoCancel(true)`、`CATEGORY_MESSAGE`、`VISIBILITY_PRIVATE` | PASS | 另有 `setShowWhen(true)` + `setWhen(updated_at/created_at/now)` |
| 21 | contentIntent 深链 | `NotificationHelper.kt:182-196` | PASS | ACTION_VIEW + `unotify://message/${msg.id}`，NEW_TASK | SINGLE_TOP |
| 22 | 通知 Action：actions ≤3 + code 自动追加 + CodeExtractor 兜底 | `NotificationHelper.kt:139-156`；`notify/CodeExtractor.kt:9-37`；`CodeExtractorTest.kt`（4 用例） | PASS | open 仅 http/https；CodeExtractor 无关键词不做裸 6 位数字提取 |
| 23 | 复制动作：透明 CopyActivity + ClipboardManager + Toast | `CopyActivity.kt:16-38`；`NotificationHelper.kt:233-242` | PASS | 无 BroadcastReceiver 后台写剪贴板（全仓 grep 确认） |
| 24 | `open` 动作仅 http/https | `NotificationHelper.kt:137,221-225`；`DetailScreen.kt:296-306`；`util/Urls.kt:47-51` | PASS | 非 http/https 丢弃/Toast |
| 25 | text 渲染：SelectionContainer + Text | `DetailScreen.kt:258-264` | PASS | 可选中复制 |
| 26 | markdown：Markwon 4.6.2（core + tables + linkify） | `DetailScreen.kt:311-348`；`app/build.gradle.kts:74-76` | PASS | `TablePlugin`/`LinkifyPlugin`；自定义 `LinkResolver` 仅 http/https 打开；`LinkMovementMethod` |
| 27 | html：WebView 安全开关 + loadDataWithBaseURL(null) | `DetailScreen.kt:362-379` | PASS | `javaScriptEnabled=false`、`domStorageEnabled=false`、`allowFileAccess=false`、`allowContentAccess=false`、`blockNetworkImage=true`、`blockNetworkLoads=true`；`loadDataWithBaseURL(null, wrapped, "text/html", "utf-8", null)` |
| 28 | html 外包 viewport + 深色适配模板 | `DetailScreen.kt:382-394` | PASS | `<meta name="viewport">` + CSS + `@media(prefers-color-scheme:dark)` + 深色显式配色覆盖 |
| 29 | code：等宽块 + 复制按钮 | `DetailScreen.kt:399-428`；验证码块 `DetailScreen.kt:192-221` | PASS | `FontFamily.Monospace`；前台 Activity context 直接写剪贴板 |
| 30 | 设置页：保持后台连接开关 | `SettingsScreen.kt:86-104`；`AppViewModel.kt:337-348` | PASS | 开关落 DataStore，启停服务 |
| 31 | 忽略电池优化（Intent + manifest 权限） | `HyperOsGuideScreen.kt:185-200`；manifest:10 `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` | PASS | 直连失败回退 `ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS` |
| 32 | HyperOS 指引页 5 项 + 打开应用详情 | `HyperOsGuideScreen.kt:69-133,173-209` | PASS | 通知权限/省电/自启动/锁定后台/电池优化 + 应用详情 + MIUI 自启动多入口回退；全部 try/catch |
| 33 | 重新连接 | `SettingsScreen.kt:111-116`；`AppViewModel.kt:350-352`；`NoticeService.kt:287-295`；`WsConnection.kt:71-81` | PASS | `ACTION_RECONNECT` → `forceReconnect()` |
| 34 | 通知权限 Android 13+ POST_NOTIFICATIONS | `UniversalNoticeApp.kt:67-81`；manifest:6 | PASS | SDK≥33 未授权时 `RequestPermission` 弹窗 |
| 35 | 安全红线：无 local.properties / 签名 / 构建产物入库 | `git status --ignored`：仅 `android/.gradle/`、`android/app/build/` 被忽略；无 `local.properties`/`*.jks`/`*.keystore`/`*.pem`/`*.p12`；根 `.gitignore:26-35` 覆盖 | PASS | debug 签名用默认 debug key，无 release 签名配置 |
| 36 | 无硬编码密钥 | 全仓 grep `api_key/secret/password/token/Bearer/uns_/un_` 赋值模式：0 命中 | PASS | 密钥仅经 Authorization 头传输 |
| 37 | Token 不落日志明文 | 全仓 `Log.*` 21 处复核：仅异常消息/状态码/URL（WS URL 仅含 since_seq，token 在头）；无 token/密码拼接 | PASS | `WsConnection.kt:123` 日志 URL 不含 token |
| 38 | 无 TODO 占位 / 额外依赖 | `app/build.gradle.kts` 依赖逐条对齐契约；未引入 Hilt/Coil/Retrofit/WorkManager 等 | PASS | `ApiClient.me()`/`MeDto` 为预留接口，当前未被 UI 调用（非缺陷） |

---

## 3. 单元测试与构建结果

### 3.1 工具链与命令

- JDK：`openjdk 17.0.2 (build 17.0.2+8-86)`，`JAVA_HOME=D:\andtools\jdk17\jdk-17.0.2`
- Android SDK：`ANDROID_HOME=D:\andtools\sdk`（platforms/android-35、build-tools/35.0.0）
- Gradle：8.9（`C:\Users\ww\.gradle\wrapper\dists\gradle-8.9-bin\...\gradle-8.9\bin\gradle.bat`）；CI 为 8.11.1（见 §5）
- 命令（离线优先；依赖均在本地 Gradle 缓存，`--offline` 一次通过，未联网拉取）：
  ```powershell
  $env:JAVA_HOME = "D:\andtools\jdk17\jdk-17.0.2"
  $env:ANDROID_HOME = "D:\andtools\sdk"
  $env:ANDROID_SDK_ROOT = "D:\andtools\sdk"
  & gradle -p "E:\home\Universal Notice\Universal Notice\android" clean testDebugUnitTest assembleDebug --offline --console=plain
  ```

### 3.2 测试结果（`testDebugUnitTest`，JUnit XML 复核）

| 测试类 | tests | failures | errors | skipped |
|---|---:|---:|---:|---:|
| CodeExtractorTest | 4 | 0 | 0 | 0 |
| PlainTextTest | 5 | 0 | 0 | 0 |
| UrlsTest | 5 | 0 | 0 | 0 |
| NotifyIdsTest（新增） | 5 | 0 | 0 | 0 |
| ReconnectPolicyTest（新增） | 5 | 0 | 0 | 0 |
| **合计** | **24** | **0** | **0** | **0** |

### 3.3 构建产物

- 任务：`clean → kspDebugKotlin → compileDebugKotlin → compileDebugUnitTestKotlin → testDebugUnitTest → packageDebug → assembleDebug`，**BUILD SUCCESSFUL in 38s，46 actionable tasks（46 executed）**，0 error。
- APK 绝对路径：`E:\home\Universal Notice\Universal Notice\android\app\build\outputs\apk\debug\app-debug.apk`
- APK 大小：**11,458,385 字节（约 10.93 MiB）**
- 合并 Manifest 复核：package=`com.universalnotice.app`、minSdk 26 / targetSdk 35、7 个权限齐全；`UnApp`、`MainActivity`（exported, singleTop, MAIN/LAUNCHER + VIEW `unotify://message`）、`CopyActivity`（exported=false, noHistory, excludeFromRecents, 透明主题）、`NoticeService`（exported=false, dataSync）、`BootReceiver`（exported=true, BOOT_COMPLETED）。
- 构建告警：`stripDebugDebugSymbols` 提示 `libandroidx.graphics.path.so`、`libdatastore_shared_counter.so` 未 strip（debug 产物，正常）。

---

## 4. 需同步的契约与文档文案（MainAgent 决策；本次未改动 docs/ 与 contracts/）

> 结论：`contracts/openapi.json`、`contracts/ws-protocol.md` 均未规定通知 ID / requestCode，**无需改契约**；仅 `docs/02 §5` 与 `docs/06 §2` 的通知 ID 表述需要补充「常驻通知保留高位 ID」说明。

### 4.1 `docs/02-架构与接口契约.md` §5「通知 ID」行（当前第 331 行）

**当前文案**：
> | 通知 ID | 使用 `message.seq`（Int）；`message_update` 用同 ID 重发（`setOnlyAlertOnce(false)` 仅在内容变化时重新提示）；`message_delete` 取消通知 |

**建议替换为**：
> | 通知 ID | 消息通知使用 `message.seq`（Int）；前台服务常驻连接通知使用与 seq 区间不相交的高位固定保留 ID（实现为 `NotifyIds.CONNECTION_NOTIFICATION_ID = 0x7F0F0001`），不得复用 1 等自增起始值，避免第一条消息（seq=1）顶替常驻通知；`message_update` 用同 ID 重发（`setOnlyAlertOnce(!reAlert)`，仅内容变化时重新提示）；`message_delete` 取消通知。各通知 Action / 深链的 PendingIntent requestCode 必须按消息 seq 派生（copy / open / 深链分段前缀），避免 `FLAG_UPDATE_CURRENT` 互相覆盖 extras |

### 4.2 `docs/06-验收清单.md` §2（当前第 59 行）

**当前文案**：
> - [ ] 通知渠道 4 个、priority→channel 映射、通知 ID=`seq`、copy 用 `PendingIntent.getActivity → CopyActivity`、open 只允许 http/https。

**建议替换为**：
> - [ ] 通知渠道 4 个、priority→channel 映射；消息通知 ID=`seq`，常驻连接通知为高位保留 ID（不与 seq 冲突）；copy 用 `PendingIntent.getActivity → CopyActivity`（requestCode 按 seq 派生）、open 只允许 http/https。

### 4.3 `workbuddy/tasks/02-android-app.md` §2.3 / §2.4（任务包口径，供 MainAgent 归档时对齐）

- §2.3 第 116 行 `startForeground(1, buildConnectionNotification())` 与 §2.4 第 144 行「连接常驻通知：ID 固定 1」与最终实现不符；建议任务包归档说明改为「连接常驻通知使用高位保留 ID（`0x7F0F0001`），消息通知 ID = `seq`」。
- §2.4 第 138/140 行 PendingIntent requestCode 写法（`msg.seq` / `100000 + msg.seq*4 + i`）建议同步为「按 seq 哈希派生，copy/open/深链分段前缀」。

### 4.4 其它文档口径（可选同步）

- `docs/07-WorkBuddy任务分配.md` 第 42 行称「本机没有 JDK17/Android SDK/Docker，Android 编译由 CI 验证」；实际本机已具备 JDK17.0.2、SDK 35、Gradle 8.9，本次已本机 clean 构建通过。是否更新该口径由 MainAgent 决定。

---

## 5. 跨范围发现（未改动，仅记录）

1. **契约/服务端一致性**：对照 `server/app/services.py:71-95` 消息字典、`server/app/routes/messages.py:67-73` 列表响应（`items/has_more/latest_seq`）、`server/app/routes/auth.py:93,134` 登录/配对响应（`token/user`），Android DTO 字段（含 `click_url/expires_at/read_at/created_at/updated_at/source.tags/actions/code`）全部对齐，未发现跨端字段不一致。
2. **REST 接口覆盖**：`ApiClient.me()`（`GET /auth/me`）与 `MeDto` 已实现但 UI 未调用，属预留；不影响验收。
3. **既有实现偏差（沿用前序交付，非本次新增）**：`CodeExtractor` 关键词正则把间隔字符放宽为 `[^\d]{0,12}`，并追加字母前缀编码规则（`G-482913`）；与 docs/02 §5 正则字面略有出入，但仍遵守「无关键词不裸提取 6 位数字」的红线，测试覆盖通过。
4. **未在其它范围发现缺陷**：未修改 `server/ console/ sdk/ connectors/ deploy/ demo/ e2e/`；本次验收仅做只读对照。

---

## 6. 遗留风险与待验证项

1. **真机/模拟器验收未执行**：本机无设备/模拟器运行；通知样式（BigText/着色/按钮/横幅）、深链冷启动、锁屏息屏 10 分钟送达、重启自启、最近任务清理后送达、断网 1 分钟后补拉，仍需按 `docs/06 §2` 真机 5 分钟步骤验收。
2. **Gradle 版本差**：本机验证用 Gradle 8.9；CI 用 8.11.1（AGP 8.7.3 支持区间内）。CI 干净环境首次拉取 Kotlin 2.0.21 / KSP 2.0.21-1.0.28 / Compose BOM 2024.12.01 / Markwon 4.6.2 等依赖，以 CI 结果为准。
3. **PendingIntent 哈希撞号**：`seqSlot` 为 26 位哈希，同一消息内各动作不撞；跨海量消息存在极低概率生日碰撞（沿用 `FLAG_UPDATE_CURRENT` 时极小概率覆盖 extras）。现实消息量下风险可忽略。
4. **HTML WebView 固定 420dp 高度**：超长 HTML 在 WebView 内滚动；未做按内容自适应高度测量。
5. **Android 15 自启限制**：`BOOT_COMPLETED` 启动 `dataSync` 前台服务受限，`BootReceiver`/`startForeground` 全程 try/catch 静默失败；极端情况下需用户手动打开一次 App。
6. **厂商 ROM 后台启动 Activity**：`CopyActivity` 依赖从通知 PendingIntent 拉起透明 Activity；HyperOS 需允许「后台弹出界面」，否则复制按钮可能无 Toast（指引页已含常驻/锁屏/悬浮相关项，「后台弹出界面」为可选补充项）。
7. **已读状态取舍**：本地已读优先，另一台设备标未读不会回清本机已读（既有取舍，前序报告 02 已记录）。
8. **4401 清会话**：服务端会话被误吊销时本机也会登出（预期行为）；清仓前已尽力调用 `/auth/logout`，失败被吞掉。
9. **HTML 安全边界**：WebView 已禁 JS/DOM Storage/文件/内容访问/网络图与网络加载；未做 HTML 内容净化（服务端 nh3 白名单清洗在 server 侧完成），App 侧不解析执行脚本。
10. **release 构建未验证**：`release` 变体 `isMinifyEnabled=false`，ProGuard 规则为预留；本次仅验证 debug。
