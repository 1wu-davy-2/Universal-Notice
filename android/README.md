# 万能通知 Android 客户端

Kotlin + Jetpack Compose + 常驻 WebSocket 的前台服务，配套 `server/`（FastAPI）使用。
当前版本 **1.4.0**（`versionCode = 5`）。接口与行为契约见仓库根 `docs/02-架构与接口契约.md`（§5）、`contracts/openapi.json`、`contracts/ws-protocol.md`。

## v1.4 增量

- 服务端版本号升至 `1.4.0`；本版 Android 客户端无业务代码改动，随 v1.4.0 重新构建 APK（`versionName 1.4.0` / `versionCode 5`），包含 v1.3 全部功能（新 N 字标品牌、系统勿扰放行、来源 SVG 图标）。

## v1.3 增量

- **新 N 字标品牌**：前景层按母版 0.88 安全区缩放重画（白 N stroke path + 右上白点）；状态栏单色 N 图标；登录页品牌头改为橙圆角方 + 白 N 字标；兜底 emoji `📣`。
- **系统勿扰放行**：设置页三档（仅紧急消息 / 高优先级及以上 / 全部消息，默认仅紧急）；`util/DndBypass.kt` 纯 Kotlin 工具 + `AppPrefs` 持久化 `dnd_bypass_mode`；`NotificationHelper.applyDndBypass` 按档控制各消息渠道 `setBypassDnd`；未授予系统勿扰豁免权限时不生效并在设置页提示。
- **来源 SVG 图标**：来源 / 消息来源模型带 `iconSvg`（`@SerialName("icon_svg")`，缺省 null 兼容旧服务端）；非空时 WebView 渲染 SVG（禁 JS / 禁网络加载），失败回退 emoji。
- **版本与单测**：`versionName 1.3.0` / `versionCode 4`；新增 `DndBypassTest` 纯 JVM 单测（normalize / 渠道列表 / label / hint），其余既有单测不变；单测总数以 CI / S3 实测报告为准。

## v1.2 增量

- **品牌与图标**：品牌橙 `#FF6900`；启动前景按母版重画（白铃铛 + 右上缺口圆 + 白点）；主题浅色 / 深色主色改为品牌橙。
- **底部导航**：已登录后为「收件箱 / 指引 / 设置」三 tab；详情页隐藏底栏；设置作为 tab 无返回箭头；HyperOS 指引作为「指引」tab。
- **收件箱分类**：顶部「全部」+ tags 聚合分类 chips（按次数降序前 8 个，带计数，横向可滚），可与搜索叠加；卡片展示验证码 chip，未读粗体 + 圆点。
- **验证码 / 密钥提取**：扩充中英文关键词、字母前缀码与常见密钥格式（`sk-` / `sk_live_` / `sk_test_` / `ghp_` / `gho_` / `github_pat_` / `AKIA` / `xoxb-`）；显式 `code` 字段优先。
- **紧急通知渠道**：新增 `messages_urgent`（IMPORTANCE_HIGH，可绕过勿扰），priority 5 走该渠道；提取到验证码时通知正文首行 `验证码：<code>`，shortText 优先展示验证码，动作「复制验证码」。
- **系统设置与勿扰豁免**：设置页新增通知权限 / 勿扰豁免 / 紧急渠道 / 电池优化入口，返回页面时刷新状态；跳转全部 try/catch 兜底。

## v1.1 增量

- 消息模型新增 `notify_at` / `notified_at`（可空，容忍字段缺失或为 null）；Room 库版本 1 → 2，提供 `MIGRATION_1_2`（`messages` 表加两列，本地已读与既有数据保留）。
- `format` 枚举扩为 `text | markdown | html | code | image | auto`：未知/空值安全回退 `text`；`auto` 视为已知值（服务端已解析为具体格式）。
- **image 格式**：详情页用 WebView 渲染 `<img src="…" style="max-width:100%;height:auto;display:block">`（先转义 `&` `"` `<` `>`），仅 image 格式放开网络图片/网络加载；html 格式的 JS / 文件 / 网络限制保持不变。通知 BigText 与收件箱列表预览摘要为 `[图片] <title>`。
- **免打扰时段**：设置页进入时 `GET /api/v1/settings` 回填；开关 + 开始/结束 HH:MM + 时区（IANA 名）；客户端先做 HH:MM 与空值校验，通过后 `PATCH /api/v1/settings`（仅提交 `quiet_hours` 子集），成功按返回的完整对象回填并 Toast「已保存」。安静时段内普通推送延后到结束时刻统一提醒，紧急（urgent）通知例外、立即送达。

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

# 2) 单元测试（纯 JVM 测试：DndBypassTest / CodeExtractorTest / MessageCategoriesTest / SystemSettingsTest /
#    PlainTextTest / MessageSummaryTest / ImageHtmlTest / QuietHoursTest / UrlsTest /
#    NotifyIdsTest / ReconnectPolicyTest）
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
│       │   │   ├── util/      PlainText / Urls / Time / NotifyIds / ReconnectPolicy / ImageHtml /
│       │   │   │              QuietHours / MessageCategories / SystemSettings / DndBypass
│       │   │   └── ui/        AppViewModel / UniversalNoticeApp / Theme / LoginScreen /
│       │   │                  InboxScreen / DetailScreen / SettingsScreen / HyperOsGuideScreen / SourceIcon(可抽)
│       │   └── res/           drawable(通知小图标/启动图标前景) · mipmap-anydpi-v26 · values
│       └── test/java/com/universalnotice/app/   DndBypass / CodeExtractor / MessageCategories / SystemSettings /
│                                               PlainText / MessageSummary / ImageHtml / QuietHours /
│                                               Urls / NotifyIds / ReconnectPolicy 测试
```

## 行为要点

- **深链**：`unotify://message/{id}`，也支持 Intent extra `message_id`（`MainActivity.onCreate` 与 `onNewIntent`）。
- **前台服务**：`NoticeService`（`foregroundServiceType="dataSync"`，常驻通知渠道 `connection`，`START_STICKY`），断线退避 `1,2,4,8,16,30,60s ±20%`，每 25s 应用层 ping，60s 无帧主动重连，网络恢复立即重连；`hello` 后按 `after_seq` 补拉。
- **通知**：消息通知 ID = `seq`；常驻连接通知使用保留的高位固定 ID（`NotifyIds.CONNECTION_NOTIFICATION_ID`），避免与自增 seq 冲突；渠道按优先级映射 `messages_low / messages_default / messages_high / messages_urgent`（priority 5 紧急渠道，可绕过勿扰）；正文为纯文本摘要（Markdown 去标记 / HTML 去标签，≤1500 字）；提取到验证码时正文首行优先展示 `验证码：<code>`；action 最多 3 个。各 PendingIntent requestCode 按消息 seq 派生，避免 `FLAG_UPDATE_CURRENT` 互相覆盖 extras。
- **复制动作**：通知按钮 → `PendingIntent.getActivity` → 透明 `CopyActivity`（读 `label/value` → 写剪贴板 → Toast「已复制：value」→ finish）。**不使用** BroadcastReceiver 在后台写剪贴板。
- **HTML 正文**：WebView 关闭 JavaScript / DOM Storage / 文件访问 / 内容访问 / 网络图片与网络加载，仅 `loadDataWithBaseURL(null, wrapped, "text/html", "utf-8", null)`。
- **image 正文**：WebView 同样关闭 JS / DOM Storage / 文件访问，但仅本条格式放开网络图片与网络加载（`blockNetworkImage=false` / `blockNetworkLoads=false`）；URL 先转义 `& " < >` 再拼进 `<img src=…>`，模板带 viewport 与深浅色背景；非 http/https URL 退回纯文本展示。
- **免打扰时段**：设置页经 `GET/PATCH /api/v1/settings` 读写 `quiet_hours`（enabled / start / end / timezone）；客户端校验 HH:MM（`^([01]\d|2[0-3]):[0-5]\d$`）与时区非空，时区合法性最终由服务端校验。这是服务端调度延后推送，与下条系统勿扰放行作用层不同。
- **系统勿扰放行（v1.3）**：设置页三档 `dnd_bypass_mode`（`urgent` 默认 / `high` / `all`）；`applyDndBypass` 需系统勿扰豁免权限，未授权返回 false 不改渠道；已授权按档对 4 个消息渠道 `setBypassDnd`（urgent 仅 `messages_urgent`，high 加 `messages_high`，all 全部）。
- **来源 SVG 图标（v1.3）**：消息 / 来源 `iconSvg` 非空时用 WebView 渲染 SVG（禁 JS / 禁网络加载 / 透明背景 36dp 圆角容器），加载失败回退 emoji；通知标题仍用 emoji（空则 `📣`）。
- **Markdown 正文**：Markwon 4.6.2（core + ext-tables + linkify），`AndroidView(TextView)`，链接由自定义 `LinkResolver` 用 `ACTION_VIEW` 打开（仅 http/https）。
- **明文 HTTP**：`usesCleartextTraffic="true"` 以便局域网自建服务器；公网部署请使用 HTTPS（`https://` → `wss://`）。
