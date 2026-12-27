# 任务 04 · SDK / 连接器 / 部署 / CI / 用户文档

> 你是 WorkBuddy 执行者。本任务交付「万能通知 Universal Notice」的接入工具、邮箱验证码连接器、部署文件、GitHub Actions CI 和三篇用户文档。**先读契约再动手。**

## 0. 工作目录与必读

- 仓库根：`E:\home\Universal Notice\Universal Notice`（下称 `<根>`）
- 必读（只读）：`<根>\docs\02-架构与接口契约.md`（全文）、`<根>\contracts\openapi.json`、`<根>\docs\01-调研报告.md`（§2 澎湃OS 设置要点，供你写 `docs/05`）
- 只能写：
  - `<根>\sdk\**`
  - `<根>\connectors\**`
  - `<根>\deploy\**`
  - `<根>\Dockerfile`、`<根>\.dockerignore`、`<根>\.env.example`
  - `<根>\.github\workflows\ci.yml`
  - `<根>\docs\03-部署指南.md`、`<根>\docs\04-接入指南.md`、`<根>\docs\05-小米澎湃OS设置指南.md`
  - `<根>\workbuddy\reports\04-sdk-connectors-deploy-ci.md`
- 禁止：改 `server/`、`android/`、`console/`、`docs/01`、`docs/02`、`docs/06`、`docs/07`、`contracts/`、`workbuddy/tasks/`、根 `README.md`；`git add/commit/push`。

## 1. Python SDK / CLI（`sdk/python/`）

- `sdk/python/unotify.py`：**单文件、纯标准库（urllib.request/json/argparse/os/sys/mimetypes）**，Python ≥3.8，可被 `import` 也可当 CLI：
  - 库 API：`UnotifyClient(base_url, token).send(**fields) -> dict`、`.send_code(code, title="验证码", source_hint=None)`、`.send_report_file(path, title, format="markdown", priority="default")`、`.ping()`。
  - 环境变量：`UNOTIFY_URL`、`UNOTIFY_TOKEN`；命令行 `--url/--token` 优先。
  - CLI 子命令：
    - `send`：`--title`、`--body`、`--body-file PATH`（`-` 表示 stdin；与 body 互斥）、`--format {text,markdown,html,code}`、`--priority {min,low,default,high,urgent,1..5}`、`--tag TAG`（可多次，或用逗号分隔）、`--code CODE`、`--copy "标签=值"`（可多次；也支持 `--copy 482913` 省略标签→"复制验证码"）、`--click URL`、`--dedup-key KEY`、`--ttl SECONDS`、`--json`（打印响应 JSON）。
    - `ping`：调用 `GET /api/v1/notify/ping` 验证 Token；失败退出码 1。
    - `test`：发一条带 `code` 与 markdown 的测试通知（标题"万能通知 · 测试"，正文含 **加粗**、列表、代码块，`code="123456"`）。
  - 错误处理：HTTP 非 2xx 解析 `{"error":{...}}` 并打印到 stderr，退出码 1；连接错误给出可读提示；`--help` 完整中文说明。
  - 用 `urllib.request.Request` 发 POST JSON，`Authorization: Bearer`，超时 15s。
- `sdk/python/test_unotify.py`（unittest）：起一个 `http.server.ThreadingHTTPServer` 本地桩（随机端口），验证 `send` 的 method/path/headers/body JSON、错误解析、`ping`；`python -m unittest discover -s sdk/python -p "test_*.py"` 必须通过。
- `sdk/examples/send.sh`（bash + curl 示例：读取 env `UNOTIFY_URL/UNOTIFY_TOKEN`，发 markdown + code + copy action）、`sdk/examples/send.mjs`（Node 18+ 原生 fetch）、`sdk/examples/send.go`（标准库 net/http，单文件 `package main`，能 `go build` 更好但不是硬要求）。
- `sdk/README.md`：5 个场景配方（验证码 / API Key 一键复制 / 日报 Markdown / 周报 HTML / 监控告警 dedup+ttl），每个给 curl 与 Python 两种写法。

## 2. 邮箱验证码连接器（`connectors/mail_code_watch/`）

- `mail_watch.py`（纯标准库：`imaplib/email/sqlite3/ssl/re/argparse/time`）：
  - 环境变量：`IMAP_HOST`、`IMAP_PORT`（默认 993）、`IMAP_USER`、`IMAP_PASS`、`IMAP_MAILBOX`（默认 `INBOX`）、`UNOTIFY_URL`、`UNOTIFY_TOKEN`、`POLL_SECONDS`（默认 15）、`STATE_PATH`（默认 `./mail_watch_state.db`）、`PUSH_NO_CODE`（默认 0：只推含验证码的邮件；=1 所有新邮件都推摘要）、`SEARCH_UNSEEN`（默认 1）。
  - 逻辑：`IMAP4_SSL(host, port, ssl_context=ssl.create_default_context())` → login → select mailbox（只读 `readonly=True`，避免误改已读状态；用 UID 追踪而不是依赖 UNSEEN，首次运行只记录最新 UID 不回推历史！）→ 轮询 `UID SEARCH UID <last_uid+1>:*`（或首次取 UINVALID 最大 UID 记录）→ `UID FETCH (RFC822)` → `email.message_from_bytes` → 提取主题/发件人/正文（multipart 递归；优先 text/plain，其次 text/html 去标签并 `html.unescape`；正确 decode charset，失败用 utf-8 errors=replace）→ `extract_code(subject, body)` → 命中则推送（title 如 `📧 邮箱验证码 · <发件人>`，format `markdown`，priority `high`，`code`、tags `["邮箱","验证码"]`、`dedup_key=f"mail:{message_id}"`、`ttl_seconds=900`；正文含发件人/主题/验证码高亮/原文摘要 ≤600 字）；未命中且 `PUSH_NO_CODE=1` 推摘要（priority default，dedup 同）。
  - 状态：SQLite 表 `state(key TEXT PRIMARY KEY, value TEXT)` 存 `last_uid`、`message_id`（防重复推送）；每封成功处理后 commit。
  - 断线重连：IMAP 异常 → 关闭、sleep 5s、重连；SIGINT 优雅退出。
  - CLI：`--once`（跑一轮就退出）、`--dry-run`（只打印不推送）、`--verbose`。
  - `extract_code(text) -> str | None` 独立函数（供测试）：正则先关键词邻近（验证码|校验码|动态码|确认码|verification code|verify code|code|otp|passcode 后 0–8 个非字母数字字符+4–8 位数字/字母数字），其次 `\b\d{6}\b` 仅当文本含"验证码/code/otp"关键词时；返回第一个捕获组；排除明显非验证码（如 8 位以上纯数字日期）。
- `tests/test_extract.py`（unittest）：中文/英文/带空格 HTML/无验证码（订单号、金额）/验证码在主题 等用例 ≥12 条；`python -m unittest discover -s connectors/mail_code_watch/tests -p "test_*.py"` 必须通过。
- `config.example.env`、`README.md`（QQ 邮箱/163 需用"授权码"而不是登录密码；Gmail 需应用专用密码；只读模式说明；在 systemd 里长跑的例子）。

## 3. 部署（根 `Dockerfile`、`.dockerignore`、`.env.example`、`deploy/`）

- 根 `Dockerfile`（多阶段；**构建上下文 = 仓库根**）：
  - 阶段 1 `FROM node:20-alpine AS console-build`：`WORKDIR /src/console`；`COPY console/package.json console/package-lock.json ./`；`RUN npm ci --no-audit --no-fund`；`COPY console/ ./`；`RUN npm run build`。
  - 阶段 2 `FROM python:3.12-slim AS runtime`：`ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 UNOTIFY_DATA_DIR=/data UNOTIFY_STATIC_DIR=/app/app/static`；`WORKDIR /app`；`COPY server/ ./`；`RUN pip install --no-cache-dir . && useradd --create-home --uid 1000 app && mkdir -p /data /app/app/static && chown -R app:app /data /app`；`COPY --from=console-build /src/console/dist/ ./app/static/`；`USER app`；`VOLUME ["/data"]`；`EXPOSE 8080`；`HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=3).status==200 else 1)"`；`CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--proxy-headers","--forwarded-allow-ips","*"]`。
- 根 `.dockerignore`：`.git`、`.github`、`android`、`data`、`workbuddy`、`docs`、`contracts`、`sdk`、`connectors`、`deploy`、`**/__pycache__`、`**/.venv`、`**/node_modules`、`**/dist`、`**/*.db`、`.env`、`*.md`（不要排除 `console/package-lock.json`）。
- 根 `.env.example`：`UNOTIFY_DOMAIN=notice.example.com`、`UNOTIFY_ADMIN_USERNAME=admin`、`UNOTIFY_ADMIN_PASSWORD=请改成强密码`、`UNOTIFY_RETENTION_DAYS=30`、`UNOTIFY_RATE_LIMIT_PER_MIN=60`、`UNOTIFY_MAX_BODY_BYTES=65536`、`UNOTIFY_CORS_ORIGINS=*`、`UNOTIFY_PUBLIC_BASE_URL=`。
- `deploy/docker-compose.yml`：`server`（`build: {context: .., dockerfile: Dockerfile}`、`restart: unless-stopped`、`environment` 用 `${VAR:-default}` 读取上面变量、`volumes: [unotify-data:/data]`、`expose: ["8080"]`）+ `caddy`（`image: caddy:2-alpine`、`restart: unless-stopped`、`depends_on: [server]`、`environment: {UNOTIFY_DOMAIN: ${UNOTIFY_DOMAIN:?请先在 .env 设置 UNOTIFY_DOMAIN}}`、`ports: 80/443/443udp`、挂载 `./Caddyfile:/etc/caddy/Caddyfile:ro` + `caddy-data:/data` + `caddy-config:/config`）；`volumes` 声明。文件里加中文注释说明执行方式：`docker compose --env-file .env -f deploy/docker-compose.yml up -d --build`（在仓库根执行）。
- `deploy/Caddyfile`：`{$UNOTIFY_DOMAIN} { encode zstd gzip; reverse_proxy server:8080 }`（Caddy 自动 HTTPS）。
- `deploy/unotify-server.service`：裸机 systemd（User=unotify、WorkingDirectory=/opt/unotify/server、EnvironmentFile=/etc/unotify.env、ExecStart=/opt/unotify/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080 --proxy-headers --forwarded-allow-ips=*、Restart=always）。
- `deploy/backup.sh`：bash，用 `python3` 的 `sqlite3.Connection.backup()` 备份 DB 到目录、保留 14 天、输出路径；支持参数 `DB_PATH DEST_DIR`。

## 4. GitHub Actions CI（`.github/workflows/ci.yml`）

- 触发：`push`（所有分支）+ `pull_request`；`concurrency: {group: ci-${{ github.ref }}, cancel-in-progress: true}`。
- jobs（全部 `runs-on: ubuntu-latest`，`actions/checkout@v4`）：
  1. **server**：`actions/setup-python@v5`（3.12，`cache: pip`，`cache-dependency-path: server/pyproject.toml`）；`working-directory: server`；`pip install -U pip`、`pip install -e ".[dev]"`、`pytest -q`。
  2. **sdk-connectors**：setup-python 3.12；`python -m unittest discover -s sdk/python -p "test_*.py" -v`；`python -m unittest discover -s connectors/mail_code_watch/tests -p "test_*.py" -v`。
  3. **console**：`actions/setup-node@v4`（node 20，`cache: npm`，`cache-dependency-path: console/package-lock.json`）；`working-directory: console`；`npm ci`、`npm run build`。
  4. **android**：`actions/setup-java@v4`（temurin 17）；`gradle/actions/setup-gradle@v4`（`gradle-version: "8.11.1"`）；`working-directory: android`；`gradle testDebugUnitTest assembleDebug --no-daemon`；成功时 `actions/upload-artifact@v4` 上传 `android/app/build/outputs/apk/debug/*.apk`（name: `universal-notice-debug-apk`，retention-days: 14，`if-no-files-found: warn`）。
  5. **docker**：`docker build -t universal-notice:ci .`。
- 每个 job 设 `timeout-minutes: 20`（android 30）。

## 5. 三篇用户文档（`docs/03` `docs/04` `docs/05`）

### `docs/03-部署指南.md`
- 前置：一台公网 Linux 服务器、域名 A 记录指向它、开放 80/443、已装 Docker + compose 插件。
- Docker 部署步骤（照抄可执行）：`git clone` → `cp .env.example .env` 并改 `UNOTIFY_DOMAIN`/管理员密码 → `docker compose --env-file .env -f deploy/docker-compose.yml up -d --build` → `docker compose ... logs server | grep "INITIAL ADMIN PASSWORD"`（未设密码时）→ 浏览器打开 `https://域名` → 登录。
- 验证：`curl https://域名/healthz`；`curl -I https://域名`。
- 裸机/systemd 部署步骤（venv、node 构建 console 拷贝到 `server/app/static`、`/etc/unotify.env`、systemd unit、Caddy/Nginx 反代片段）。
- 升级、备份（`deploy/backup.sh` + cron 例子 + docker volume 备份）、恢复、日志查看、常见问题（域名未解析导致 Caddy 证书失败、端口占用、防火墙、`INITIAL ADMIN PASSWORD` 找不到、SQLite 权限）。
- 安全提示：必须 HTTPS（Token 明文传输风险）、强密码、不要把 `/data` 暴露公网、定期轮换来源 Token。

### `docs/04-接入指南.md`
- 先讲清模型：Source（来源）→ Token（`uns_`）→ `POST /api/v1/notify`。
- 控制台创建来源 → 复制 Token（只显示一次）。
- 5 个场景的可复制示例（curl + Python SDK / `unotify.py`）：
  1. 邮箱验证码（含 `code`、`priority:"high"`、`ttl_seconds:600`、`actions` 说明）；
  2. Bot 生成的 API Key / 长密钥（`format:"code"`、`code`、copy 动作、`ttl_seconds:3600` 或更长）；
  3. AI 日报（Markdown 文件：`--body-file report.md --format markdown --title "AI 日报 · 12-27"`；`unotify.py` 与 heredoc curl）；
  4. 周报 HTML（`--format html`；提示服务端会白名单清洗，允许的标签）； 
  5. 监控告警（`dedup_key` 原地更新 + `ttl_seconds` 自动过期，恢复时用新 dedup 或更新）。
- 字段速查表（title/body/format/priority/tags/code/actions/click_url/dedup_key/ttl_seconds）与限额/错误码表。
- ntfy 兼容接口：curl 示例 + 说明可直接被支持 ntfy 的工具（如 Apprise 的 ntfy 目标）指向 `https://域名/api/v1/ntfy/<来源slug>`（提示以各工具文档为准，先 `--dry-run`/发测试验证）。
- 邮箱连接器：配置与运行（`python connectors/mail_code_watch/mail_watch.py --once --dry-run`）。
- AI Agent 接入建议：把 `sdk/python/unotify.py send ...` 当工具命令，或直接 HTTP POST。

### `docs/05-小米澎湃OS设置指南.md`
- 目标机型：小米澎湃 OS 1.0.47（Android 14）。一步步写清（菜单名随版本略有差异，给出主路径与搜索关键词）：
  1. 安装 APK 并首次登录（输入服务器地址 / 配对码）；允许通知（Android 13+ 通知权限）。
  2. 设置 → 应用 → 管理应用 → 万能通知：开启「自启动」；「省电策略/电池」→「无限制」；关闭「暂停闲置应用活动」（若有）；「通知管理」→ 允许通知、锁屏通知、悬浮通知、桌面角标、通知音/振动；应用权限里找「锁屏显示」「后台弹出界面」「常驻通知」并允许（有则开）。
  3. 多任务界面：长按万能通知卡片 → 点锁形图标（锁定后台）。
  4. 设置 → 电池：关闭省电模式/超级省电；应用智能省电里确认是「无限制」；系统「电池优化」中设为「不优化」（App 设置页有按钮直达）。
  5. App 设置页 → HyperOS 设置指引：逐项确认；开启「保持后台连接」。
  6. 验证清单：锁屏放 10 分钟 → 控制台发测试通知应立刻收到；重启手机 → 不解锁/或解锁后应收到；最近任务一键清理后仍能收到（若失败回到步骤 2/3）。
  7. 常见问题：通知栏有但锁屏不亮（锁屏通知/锁屏来通知时亮屏）、没有声音（渠道被静音/免打扰）、延迟（省电模式/超级省电/自动任务）、复制按钮无效（Android 后台剪贴板限制→本 App 用透明 Activity 实现，若仍失败请点通知进 App 复制）、更新系统后设置被重置。
- 写明：不依赖 Google 服务 / 不需要 MI Push；如果系统仍然杀进程，属于系统策略，App 重连后会补拉消息（`since_seq`）。

## 6. 自检（必须执行并写进报告）

```powershell
# SDK + 连接器单测（本机 python 3.13 可用）
& python -m unittest discover -s "E:\home\Universal Notice\Universal Notice\sdk\python" -p "test_*.py" -v
& python -m unittest discover -s "E:\home\Universal Notice\Universal Notice\connectors\mail_code_watch\tests" -p "test_*.py" -v
# CLI 帮助
& python "E:\home\Universal Notice\Universal Notice\sdk\python\unotify.py" --help
# YAML/语法粗检（本机没有 PyYAML，用文本检查 + 确认缩进）
Get-Content "E:\home\Universal Notice\Universal Notice\.github\workflows\ci.yml" -TotalCount 20
```
本机没有 Docker，**不要**尝试安装或启动 Docker；Dockerfile / compose 无法本机验证，在报告里如实写"待 CI/服务器验证"。CI 的 YAML 请严格缩进（2 空格），job 名/路径与上文完全一致。

## 7. 完成报告（`<根>\workbuddy\reports\04-sdk-connectors-deploy-ci.md`）

```markdown
# 04-sdk-connectors-deploy-ci 交付报告
- 状态：完成 / 部分完成 / 阻塞
- 文件清单（按目录分组）
- 自检结果（unittest 通过数量、--help 输出摘要）
- CI 五个 job 的路径/命令是否与契约一致（逐项核对）
- 未验证项（Docker、真实 IMAP、真实 ntfy 客户端）
- 风险点 / 给验收人的提示
```