# 04 · 服务端 + SDK + 连接器 + 部署 + CI 交付验收报告（accept-delivery）

- **验收结论：修复后通过**（实测 3 套单测全绿；临时真实服务 + SDK CLI / ntfy 联调通过；红线、CI、部署配置、文档静态审查一致；共修复 2 个文件、2 类文档一致性问题）。
- 验收范围：`server/`、`sdk/`、`connectors/`、`deploy/`、`.github/`、根 `Dockerfile` / `.dockerignore` / `.env.example` / `README.md`、`docs/03` / `docs/04` / `docs/05`，对照 `docs/06-验收清单.md` 任务 01 / 任务 04、`docs/02-架构与接口契约.md`、`workbuddy/reports/01-server-core.md`、`04-sdk-connectors-deploy-ci.md`。
- 执行环境：Windows 本机，PowerShell（未用 Bash）；Python 解释器 `server/.venv/Scripts/python.exe`（Python 3.13.14）。本机无 Docker。
- 边界：未修改 `demo/`、`e2e/`、`workbuddy/tasks/`、`console/`、`android/`、`contracts/`、`docs/01/02/06/07`、`LICENSE`；未执行 `git add/commit/push`；报告内不记录明文 Token / 密码。

---

## 1. 逐项检查表

| # | 项目 | 命令 / 依据 | 结果 | 备注 |
|---|---|---|---|---|
| 1 | 服务端单元测试 | `server/.venv/Scripts/python.exe -m pytest -q`（工作目录 `server/`） | ✅ **105 passed**，1 warning（49.43s） | 与背景基线一致 |
| 2 | Python SDK 单元测试 | `python -m unittest discover -s sdk/python -p "test_*.py"` | ✅ **36 tests OK** | 纯标准库，未装第三方依赖 |
| 3 | 邮箱连接器单元测试 | `python -m unittest discover -s connectors/mail_code_watch/tests -p "test_*.py"` | ✅ **57 tests OK** | 与连接器 README 声明一致 |
| 4 | 临时服务启动 | `uvicorn app.main:app --app-dir server --host 127.0.0.1 --port 18081`；`UNOTIFY_DATA_DIR=%TEMP%\unotify-accept-01`、`UNOTIFY_ADMIN_USERNAME=admin`、临时管理员密码、`UNOTIFY_RATE_LIMIT_PER_MIN=300` | ✅ `/healthz` 轮询返回 200，`{"status":"ok","version":"1.0.0",...}` | 数据目录在 `%TEMP%`，未污染仓库 `./data` |
| 5 | 登录 + 建来源 | `POST /api/v1/auth/login` → `POST /api/v1/sources`（slug `accept`） | ✅ 201；`GET /api/v1/sources` 列表仅含 `token_prefix`，**不含明文 Token** | 明文凭据仅创建时返回一次 |
| 6 | SDK `ping`（自检 Token） | `python sdk/python/unotify.py ping` | ✅ `✓ Token 有效 · 来源 #1「验收来源」 slug=accept enabled=True` | 未发消息 |
| 7 | SDK `test`（内置测试通知） | `python sdk/python/unotify.py test` | ✅ 落库 seq=1，`code=123456`，标题「万能通知 · 测试」 | 与 docs/05 示例一致 |
| 8 | 推送 Markdown + code + 高优先级 | `send --title 验收 Markdown --format markdown --priority high --body "# 标题 / 项1 / 项2" --code 778899 --json` | ✅ 落库 seq=2，`code=778899`，自动追加 1 个复制动作 | code 无 copy 动作时服务端自动补「复制验证码」 |
| 9 | 推送纯文本 | `send --title 纯文本通知 --body "这是一条纯文本消息" --format text` | ✅ 落库 seq=3 | format=text |
| 10 | 推送 code 格式 + 自定义复制动作 | `send --body-file <key.txt> --format code --copy "复制 Key=sk-..."` | ✅ 落库 seq=4，actions=1 | `--body-file -` 支持 stdin（代码已核对） |
| 11 | HTML 白名单清洗 | `send --format html --body '<script>alert(1)</script><p onclick=x>hi <b>ok</b></p>'` | ✅ 落库 seq=5；入库 body 为 `<p>hi <b>ok</b></p>`，`<script>` 与 `onclick` 已剥离，`<b>` 保留 | nh3 白名单生效 |
| 12 | dedup_key 原地更新 + TTL | 同 `--dedup-key disk-accept --ttl 3600` 连发两次 | ✅ seq=6；第二次 HTTP 200 `updated:true`，`id`/`seq` 不变，`read_at` 清空 | 同来源内去重；过期消息不参与命中 |
| 13 | ntfy 兼容（Header 风格） | `POST /api/v1/ntfy/accept`，头 `Title/Priority/Tags/Markdown/Actions` | ✅ 落库 seq=7，`format=markdown`，`tags=[web, ntfy]`，`actions[0].value=112233`，`view`→`open`、`copy` 保留 | curl 直发；中文头路径由服务端 latin-1→UTF-8 还原 |
| 14 | 消息落库核对 | `GET /api/v1/messages`（会话 Token） | ✅ 共 8 条（dedup 合并后计数正确），seq/格式/优先级/动作/code/tags 与推送一致 | 含 seq=8 的 body-file 消息 |
| 15 | 错误鉴权 | `GET /api/v1/notify/ping` 带无效 `uns_bad_bad` | ✅ **401** `unauthorized` | 无效/停用/错误 Token 路径有效 |
| 16 | 根路径回退 | `GET /`（未放置控制台产物） | ✅ JSON `{"name":...,"version":"1.0.0","message":"console not built"}` | 静态目录为空时不返回 404/目录穿越 |
| 17 | Token 仅存哈希（红线） | `server/app/security.py`：`hash_token=sha256(token).hexdigest()`；DB `token_hash` 列；登录密码 PBKDF2-SHA256 200000 次 | ✅ 库内无明文 Token；日志不打印 Token/密码明文（唯一例外：首次启动生成的管理员密码打印一次） | 见 §2 红线核查 |
| 18 | 字段校验与限额（红线） | `models.py` / `services.py`：title≤120、body≤65536 字节、tags≤10×24、code≤256、actions≤3（label≤20/value≤1024）、click_url≤2048、dedup_key≤64、ttl 60–2592000 | ✅ 超限返回 413 `payload_too_large` / 422 `validation_error`；限流 429 带 `Retry-After` 头 | 与 docs/04 §3 字段表一致 |
| 19 | 配置文件无真实密钥（红线） | `.env.example`、`connectors/.../config.example.env`、`deploy/unotify.env.example` | ✅ 均为占位符/示例值，无真实 Token/密码；`.gitignore` 忽略 `.env`、`.venv/`、`data/`、`*.db*`、`node_modules/`、`dist/`、`build/`、`.gradle/` | 无被提交的密钥/构建产物 |
| 20 | CI 工作流 | `.github/workflows/ci.yml`：5 个 job（server / sdk-connectors / console / android / docker） | ✅ YAML 合法；路径、命令、版本与仓库结构一致（Python 3.12、Node 20、JDK 17 temurin、Gradle 8.11.1；Android 产物路径 `android/app/build/outputs/apk/debug/*.apk`） | 详见 §3.2 |
| 21 | Docker / Compose 静态一致性 | 根 `Dockerfile`（两阶段：Node 构建控制台 → Python 运行时）、`deploy/docker-compose.yml`、`Caddyfile`、systemd、`backup.sh` | ✅ 端口 8080、`/data` 卷、`UNOTIFY_*` 变量名、控制台 dist 路径、`/healthz` 健康检查、Caddy `server:8080` 反代相互一致 | 本机无 Docker，未实际 `docker build`（见 §6 风险） |
| 22 | 文档与实现一致性 | `docs/03` / `docs/04` / `docs/05`：命令、路径、默认值、Token 格式、端口、环境变量、接口 | ✅ 核对一致；发现 1 处前缀示例长度不符，已修复（见 §4） | 旧 MIT 许可表述全仓复查无残留 |
| 23 | 临时进程与现场清理 | 收尾停止临时 uvicorn 进程；删除 `%TEMP%\unotify-accept-01` 与日志 | ✅ 仓库内无 `*.db/-wal/-shm`；18081 端口已释放；未留下半截文件 | 另有一个 18082 端口的既有进程属其它会话，未触碰 |

---

## 2. 红线与安全核查（任务 01 / 04 范围内）

| 红线项 | 实现位置 | 核查结论 |
|---|---|---|
| 来源 / 会话 Token 只存哈希 | `security.py` `hash_token`（SHA-256 hex）；`sources.token_hash` / `sessions.token_hash` | ✅ 明文 Token 仅在创建/轮换响应中出现一次；列表与详情接口只回 `token_prefix`（前 10 字符） |
| 管理员密码哈希 | `security.py` `hash_password`：`pbkdf2_sha256$200000$<salt>$<hash>`，20 万次迭代；`verify_password` 常数时间比较 | ✅ 未知用户名走 dummy hash 防时序侧信道 |
| HTML 白名单清洗 | `sanitize.py`（nh3）；`normalize_payload` 仅对 `format=html` 清洗 | ✅ 剥离 `script` / 事件属性 / 内联 `style`；联调实测 `<b>` 等语义标签保留 |
| 限流 | `ratelimit.py` 滑动窗口；来源默认 60/min/来源、登录 5/min/IP、会话 300/min/IP | ✅ 超限 429 且带 `Retry-After`；`expose_headers=["Retry-After"]` |
| 静态目录 / 防目录穿越 | `main.py` `resolve_static_dir` + SPA fallback 保留前缀（`api/healthz/assets/...` 404） | ✅ 无控制台产物时根路径返回 JSON 提示，不暴露目录 |
| 错误响应统一格式 | `errors.py` `ApiError`；异常处理器统一 `{"error":{"code","message","details"}}` | ✅ 400/401/403/404/409/413/422/429/500 映射齐全 |
| `.env.example` 不含真实密钥 | 根 `.env.example`、连接器 / 部署模板 | ✅ 占位值；注释提示上线前改强密码 |
| `.gitignore` 忽略本地态 | `.gitignore`：`.venv/`、`data/`、`*.db*`、`node_modules/`、`dist/`、`build/`、`.gradle/`、`*.egg-info/`、`__pycache__/` | ✅ `git ls-files` 未跟踪任何密钥 / 数据库 / 构建产物 |

> 控制台 iframe 沙箱、Android WebView 禁 JS / 复制 Activity / 前台服务类型等红线属 `console/`、`android/` 范围，本轮仅做静态核查（见 §5），未改动。

---

## 3. 实测输出摘要

### 3.1 单元测试（复跑两次，结果一致）

```text
=== SDK ===
Ran 36 tests in 2.882s  → OK
=== Connector ===
Ran 57 tests in 0.330s   → OK
=== Server pytest ===
105 passed, 1 warning in 49.43s
```

连接器缺配置冒烟（退出码 2，无堆栈）：

```text
✗ 配置缺失：IMAP_HOST, IMAP_USER, IMAP_PASS
  请参考 connectors/mail_code_watch/config.example.env 设置环境变量后再运行。
  提示：QQ 邮箱 / 163 邮箱的 IMAP_PASS 是「授权码」而不是登录密码；Gmail 需使用应用专用密码。
exit=2
```

### 3.2 真实服务联调（端口 127.0.0.1:18081，临时数据目录 `%TEMP%\unotify-accept-01`）

启动（等价命令，PowerShell）：

```powershell
$py = "server\.venv\Scripts\python.exe"
$env:UNOTIFY_DATA_DIR = "$env:TEMP\unotify-accept-01"
$env:UNOTIFY_ADMIN_USERNAME = "admin"
$env:UNOTIFY_ADMIN_PASSWORD = "<临时密码，不入库报告>"
$env:UNOTIFY_RATE_LIMIT_PER_MIN = "300"
& $py -m uvicorn app.main:app --app-dir server --host 127.0.0.1 --port 18081
```

- `/healthz`：200，`{"status":"ok","version":"1.0.0","time":"...Z"}`。
- 登录后创建来源 `accept`；`GET /api/v1/sources` 响应项无 `token` 字段（仅 `token_prefix`）。
- SDK CLI 实测关键回显：
  - `ping` → `✓ Token 有效 · 来源 #1「验收来源」 slug=accept enabled=True`
  - `test` → `seq=1`，`code=123456`
  - Markdown 高优先级 + code=778899 → `seq=2`，actions=1
  - 纯文本 → `seq=3`
  - code 格式 + body-file + 复制动作 → `seq=4`，actions=1
  - HTML 清洗 → `seq=5`，body `<p>hi <b>ok</b></p>`
  - dedup 二次推送 → `seq=6`，`updated:true`，id/seq 不变
- ntfy Header 兼容（curl）：`seq=7`，`format=markdown`，`tags=["web","ntfy"]`，`actions=[{"type":"copy","label":"复制验证码","value":"112233"}]`。
- `GET /api/v1/messages`：8 条消息，字段与推送一致；`latest_seq=8`。
- 错误 Token 打 ping → HTTP 401。
- 收尾：进程停止、临时目录与日志删除；仓库内无数据库文件。

### 3.3 CI 与部署静态核查

**CI（`.github/workflows/ci.yml`）**

| Job | 工作目录 | 关键步骤 | 版本/产物 | 核查 |
|---|---|---|---|---|
| server | `server/` | `pip install -e ".[dev]"` → `pytest -q` | Python 3.12 | ✅ 依赖声明与 `pyproject.toml` dev extras 一致 |
| sdk-connectors | 仓库根 | 两个 `unittest discover`（`sdk/python`、`connectors/mail_code_watch/tests`） | Python 3.12 | ✅ 路径与测试文件存在 |
| console | `console/` | `npm ci` → `npm run build`（`tsc --noEmit && vite build`） | Node 20 | ✅ `package.json` scripts / `package-lock.json` 存在 |
| android | `android/` | `setup-java` temurin 17 → `setup-gradle 8.11.1` → `gradle testDebugUnitTest assembleDebug`，上传 `app/build/outputs/apk/debug/*.apk` | JDK 17 / Gradle 8.11.1 / compileSdk 35 | ✅ 与 `android/README.md` 产物路径一致 |
| docker | 仓库根 | `docker build -t universal-notice:ci .` | 根 Dockerfile | ✅ 构建上下文与 `.dockerignore` 排除项一致 |

**部署配置一致性**

| 项 | 配置 | 核查 |
|---|---|---|
| 服务端口 | Compose `server` 暴露 8080；Dockerfile `EXPOSE 8080` + CMD `--port 8080`；systemd `--host 127.0.0.1 --port 8080`；Caddy `reverse_proxy server:8080` | ✅ 一致 |
| 数据卷 | Compose 卷 `unotify-data` → 容器 `/data`；Dockerfile `ENV UNOTIFY_DATA_DIR=/data`、`VOLUME ["/data"]`；`backup.sh` 在线热备份 + 保留 14 天 | ✅ 一致 |
| 环境变量 | Compose / systemd / 模板变量名与 `config.py` `UNOTIFY_*` 映射一致（`ADMIN_USERNAME/ADMIN_PASSWORD/RETENTION_DAYS/RATE_LIMIT_PER_MIN/MAX_BODY_BYTES/CORS_ORIGINS/PUBLIC_BASE_URL/PAIRING_TTL_SECONDS/WS_PING_SECONDS`） | ✅ `UNOTIFY_DOMAIN` 仅供 Caddy 使用，服务端不读取，不影响运行 |
| 健康检查 | Dockerfile `HEALTHCHECK` 打 `http://127.0.0.1:8080/healthz`；文档排错同样用 `/healthz` | ✅ 路径一致 |
| 控制台产物 | 镜像阶段 1 `console/dist/` → 阶段 2 `./app/static/`；`resolve_static_dir` 默认 `<server>/app/static` | ✅ 与 `docs/03` 裸机拷贝步骤一致 |
| 反向代理 | Caddyfile `{$UNOTIFY_DOMAIN} { encode zstd gzip; reverse_proxy server:8080 }`；Nginx 片段含 `Upgrade/Connection` 头与长连接超时 | ✅ WS 代理要点齐全 |

---

## 4. 修复清单

| 文件 | 问题 | 改动 |
|---|---|---|
| `docs/04-接入指南.md` | §1.1 ping 示例的 `token_prefix` 写成 8 位示例 `uns_a1B2`，与实现前 10 字符前缀（`uns_` + 6 位，`security.py` `TOKEN_PREFIX_LENGTH=10`）及同文档 §1.1 表述不符 | 示例改为 `uns_a1B2c3`（10 字符），与 §1.1 及实现一致 |
| `README.md` | 仓库结构与文档索引未列出已存在的 `docs/03/04/05`；阶段表述停留在「任务包已就绪」 | 结构注释补齐 03/04/05；文档索引表新增 03/04/05 三行；阶段表述更新为「已交付，验收后统一推送」；MITNC-1.0 许可段落未改动 |

> 本次未改任何服务端 / SDK / 连接器代码；上述修复后已复跑三套单测，结果仍为 105 / 36 / 57 全绿。

---

## 5. 跨范围发现（未改动，仅记录）

1. **本地工作目录残留构建产物**（均被 `.gitignore` 忽略，`git ls-files` 未跟踪）：`console/node_modules/`、`console/dist/`、`android/.gradle/`、`android/app/build/`。不影响仓库内容；后续打交付 tar 包时应按 `.gitignore` 排除，避免把依赖/产物打进包。
2. **契约文档前缀长度文字偏差（只读范围）**：`docs/02-架构与接口契约.md` §1.2 写「前 8 位」，实现取前 10 字符（任务书 §2.2 与 `schema.sql` 注释为 10）。该偏差已在 `workbuddy/reports/01-server-core.md` 记录；`docs/02` 属禁止修改范围，本轮未改。
3. **控制台 / Android 红线静态核查（只读）**：
   - `console/src/components/HtmlPreview.tsx`：iframe `sandbox=""`（空串最严格），代码注释明确「绝不添加 allow-scripts」；未发现 `allow-scripts` / `sandbox=` 放开。
   - `android/`：`DetailScreen.kt` / `NoticeService.kt` 相关；`WebView.javaScriptEnabled=false`；`CopyActivity` + `setPrimaryClip` 透明 Activity 写剪贴板；`AndroidManifest.xml` 含 `POST_NOTIFICATIONS`、`FOREGROUND_SERVICE_DATA_SYNC`，服务 `foregroundServiceType="dataSync"`。与红线要求一致，本轮未在真机/模拟器复测。
4. **连接器端到端未接真实邮箱**：本轮以单元测试 + 缺配置冒烟覆盖；真实 IMAP 轮询 → 推送链路需在有邮箱授权码的环境补测（连接器 README §4 已列各邮箱授权码取法）。
5. **SDK 对真实服务端联调（补 04 报告遗留项）**：`04-sdk-connectors-deploy-ci.md` 记录当时本机未起服务端、SDK 仅用 HTTP 桩覆盖；本轮已用真实 uvicorn 完成 `ping/test/send(text/markdown/code/html/dedup/ttl/body-file)` 与 ntfy 联调，见 §3.2。

---

## 6. 遗留风险与未覆盖项

1. **未做镜像级验证**：本机无 Docker，`Dockerfile` 两阶段构建、`npm ci`、控制台 dist 拷贝、Caddy 自动 HTTPS 仅做静态一致性核查，未实际 `docker build` / `up -d`；建议有 Docker 环境后按 `docs/03` §1 复跑一遍冒烟。
2. **未做真机 App 推送 / WS 保活联调**：Android 侧由 `accept-android.md` 另行验收；本轮服务端 WS 广播与消息落库已验证，未在真机上核对通知到达与保活。
3. **e2e 脚本本轮未重跑**：`e2e/acceptance.py`（62/62）为既有基线结果，`e2e/` 属只读范围；本次未修改其依赖的服务端契约，未复跑。
4. **契约文档文字偏差未修正**：`docs/02` 前缀长度「前 8 位」表述与实现（10 字符）不一致，因属禁改范围保留；后续文档修订时应同步。
5. **示例占位 Token / 授权码**：各示例与模板中的 `uns_xxx`、`482913` 均为占位值；上线前需替换为控制台新建来源的真实 Token，勿把示例值贴入生产环境。
6. **会话 Token 生命周期**：服务端会话有效期按契约 7 天（`un_` 前缀），登录失败 5/min/IP、会话 300/min/IP 限流为代码内默认值，未暴露为环境变量；如需调整需改代码（与契约一致，非缺陷）。
