# 万能通知 Android 客户端

Kotlin + Jetpack Compose + 常驻 WebSocket 的前台服务，配套 `server/`（FastAPI）使用。
接口与行为契约见仓库根 `docs/02-架构与接口契约.md`（§5）、`contracts/openapi.json`、`contracts/ws-protocol.md`。

## 环境要求

- JDK 17
- Android SDK：`compileSdk = 35`（Platform 35 + Build-Tools 35.0.0）
- Gradle **8.11.1**（AGP 8.7.3 / Kotlin 2.0.21 / KSP 2.0.21-1.0.28 / Compose BOM 2024.12.01，版本已钉死在 `build.gradle.kts`）
- 或者直接使用 Android Studio（Ladybug 及以上，自带 JDK 17）

> 本仓库**不包含** Gradle Wrapper（`gradlew` / `gradle-wrapper.jar` 未提交），请用本机 Gradle 8.11.1 或 Android Studio 打开 `android/` 目录。
> CI（`.github/workflows/ci.yml`）直接调用 `gradle -p android testDebugUnitTest assembleDebug --no-daemon`。

## 构建

```bash
# 1) 指定 JDK 17 与 Android SDK
export JAVA_HOME=/path/to/jdk17
export ANDROID_HOME=/path/to/android-sdk      # 或在 android/local.properties 写 sdk.dir（该文件不入库）

# 2) 单元测试（纯 JVM 测试：CodeExtractorTest / PlainTextTest / UrlsTest / NotifyIdsTest / ReconnectPolicyTest）
gradle -p android testDebugUnitTest

# 3) 打 debug APK
gradle -p android assembleDebug
# 产物：android/app/build/outputs/apk/debug/app-debug.apk
```

> `android/local.properties`、`android/.gradle/`、`android/app/build/` 均已在根 `.gitignore` 中忽略，不要提交。

## 安装到手机

1. 手机开启「开发者选项 → USB 调试」，连接电脑后：
   ```bash
   adb install -r android/app/build/outputs/apk/debug/app-debug.apk
   ```
   或把 `app-debug.apk` 传到手机，用文件管理器点击安装（需允许「安装未知来源应用」）。
2. 打开「万能通知」，填服务器地址（如 `https://notice.example.com` 或 `http://192.168.1.10:8080`）：
   - 「密码登录」：用户名 + 密码；
   - 「配对码」：先在网页控制台「设置」生成 6 位配对码，5 分钟内输入即可。
3. 首次登录后允许通知权限；通知栏出现常驻通知「万能通知 正在保持连接（点击打开）」即表示前台服务已运行。
4. 小米 / 红米（HyperOS / MIUI）手机请按 App 内「设置 → HyperOS 设置指引」打开：通知权限、省电无限制、自启动、锁定后台、忽略电池优化。

## 目录结构

```
android/
├── settings.gradle.kts / build.gradle.kts / gradle.properties
├── app/
│   ├── build.gradle.kts / proguard-rules.pro
│   └── src/
│       ├── main/
│       │   ├── AndroidManifest.xml
│       │   ├── java/com/universalnotice/app/
│       │   │   ├── UnApp.kt / MainActivity.kt / CopyActivity.kt / BootReceiver.kt
│       │   │   ├── data/      Models / ApiClient / AppSettings / AppDb / Repository
│       │   │   ├── service/   ConnectionState / WsConnection / NoticeService
│       │   │   ├── notify/    NotificationHelper / CodeExtractor
│       │   │   ├── util/      PlainText / Urls / Time / NotifyIds / ReconnectPolicy
│       │   │   └── ui/        AppViewModel / UniversalNoticeApp / Theme / LoginScreen /
│       │   │                  InboxScreen / DetailScreen / SettingsScreen / HyperOsGuideScreen
│       │   └── res/           drawable(通知小图标/启动图标前景) · mipmap-anydpi-v26 · values
│       └── test/java/com/universalnotice/app/   CodeExtractorTest / PlainTextTest / UrlsTest / NotifyIdsTest / ReconnectPolicyTest
```

## 行为要点

- **深链**：`unotify://message/{id}`，也支持 Intent extra `message_id`（`MainActivity.onCreate` 与 `onNewIntent`）。
- **前台服务**：`NoticeService`（`foregroundServiceType="dataSync"`，常驻通知渠道 `connection`，`START_STICKY`），断线退避 `1,2,4,8,16,30,60s ±20%`，每 25s 应用层 ping，60s 无帧主动重连，网络恢复立即重连；`hello` 后按 `after_seq` 补拉。
- **通知**：消息通知 ID = `seq`；常驻连接通知使用保留的高位固定 ID（`NotifyIds.CONNECTION_NOTIFICATION_ID`），避免与自增 seq 冲突；渠道按优先级映射 `messages_low / messages_default / messages_high`；正文为纯文本摘要（Markdown 去标记 / HTML 去标签，≤1500 字）；action 最多 3 个。各 PendingIntent requestCode 按消息 seq 派生，避免 `FLAG_UPDATE_CURRENT` 互相覆盖 extras。
- **复制动作**：通知按钮 → `PendingIntent.getActivity` → 透明 `CopyActivity`（读 `label/value` → 写剪贴板 → Toast「已复制：value」→ finish）。**不使用** BroadcastReceiver 在后台写剪贴板。
- **HTML 正文**：WebView 关闭 JavaScript / DOM Storage / 文件访问 / 内容访问 / 网络图片与网络加载，仅 `loadDataWithBaseURL(null, wrapped, "text/html", "utf-8", null)`。
- **Markdown 正文**：Markwon 4.6.2（core + ext-tables + linkify），`AndroidView(TextView)`，链接由自定义 `LinkResolver` 用 `ACTION_VIEW` 打开（仅 http/https）。
- **明文 HTTP**：`usesCleartextTraffic="true"` 以便局域网自建服务器；公网部署请使用 HTTPS（`https://` → `wss://`）。
