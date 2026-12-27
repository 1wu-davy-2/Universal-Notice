# 04-sdk-connectors-deploy-ci 交付报告

- 状态：**完成**（代码 / 文档 / 本机可做的自检全部完成；Docker 构建、真实 IMAP、真实 ntfy 客户端、真机未在本机验证，见 §4）

---

## 1. 文件清单（按目录分组）

### `sdk/`
| 文件 | 说明 |
|---|---|
| `sdk/python/unotify.py` | 单文件 Python SDK + CLI（纯标准库 `urllib.request/json/argparse/os/sys`，Python ≥3.8）。库 API：`UnotifyClient(base_url, token)`、`.send(**fields)`、`.send_code(code, title="验证码", source_hint=None, ttl_seconds=600)`、`.send_report_file(path, title, format="markdown", priority="default")`、`.ping()`、`.from_env()`；异常 `UnotifyError(status, code, message, details)`。CLI：`send / ping / test`，全局 `--url/--token`（也可写在子命令后，优先于环境变量），`send` 支持 `--title --body/--body-file(-=stdin) --format --priority --tag --code --copy --click --dedup-key --ttl --json`，退出码 0/1/2，`--help` 全中文说明 + 6 个示例 |
| `sdk/python/test_unotify.py` | 36 个 unittest（`ThreadingHTTPServer` 随机端口桩）：请求 method/path/Authorization/Content-Type/JSON 体（含中文不转义）、`None` 字段省略与 `click`/`ttl` 别名、422/413/429/401 错误解析、非 JSON 错误体回退、连接拒绝可读提示、`send_code`/`send_report_file`/`ping`、CLI 全参数/`--body-file` 文件与 stdin/互斥参数/`--copy` 解析/环境变量与 `--url --token` 优先级/退出码/`test` 命令/`--help`（子进程实跑） |
| `sdk/examples/send.sh` | bash + curl：`UNOTIFY_URL/UNOTIFY_TOKEN`，Markdown + `code` + copy 动作 + click + dedup + ttl |
| `sdk/examples/send.mjs` | Node 18+ 原生 `fetch`，导出 `notify()` / `sendCode()`，可直接运行 |
| `sdk/examples/send.go` | Go 标准库 `net/http` 单文件 `package main`（`go build` 实测通过） |
| `sdk/README.md` | 库用法表、CLI 速查、5 个场景配方（验证码 / API Key 一键复制 / 日报 Markdown / 周报 HTML / 告警 dedup+ttl），每个都给 curl + Python + CLI 写法 |

### `connectors/mail_code_watch/`
| 文件 | 说明 |
|---|---|
| `mail_watch.py` | 纯标准库单文件（`imaplib/email/sqlite3/ssl/re/argparse/time/signal/urllib`）。`IMAP4_SSL(host, port, ssl_context=ssl.create_default_context())` → `login` → `select(mailbox, readonly=True)`；首次运行只记最大 UID 不回推；之后 `UID SEARCH UID <last_uid+1>:*`（`SEARCH_UNSEEN=1` 时并上 `UNSEEN`）→ `UID FETCH (RFC822)` → `email.message_from_bytes` → 主题/发件人 RFC2047 解码（UTF-8/GBK 兼容）→ 正文 multipart 递归（优先 text/plain，其次 text/html 去标签 + `html.unescape`）→ `extract_code(主题) or extract_code(正文)` → 推送（`📧 邮箱验证码 · <发件人>`、markdown、high、`code`、tags `["邮箱","验证码"]`、copy 动作、`dedup_key=mail:<Message-ID>` 截断 64、`ttl_seconds=900`、正文含发件人/主题/验证码代码块/原文摘要 ≤600 字）；未命中且 `PUSH_NO_CODE=1` 推摘要（priority default、ttl 3600）；SQLite `state(key,value)` 存 `last_uid`/`message_id`；IMAP 异常 → 关闭 + sleep 5s + 重连；推送失败保留游标下轮重试；SIGINT 优雅退出；CLI `--once/--dry-run/--verbose`；缺配置退出码 2 且不抛堆栈 |
| `tests/test_extract.py` | 57 个 unittest：`ExtractCodeTests` 27 条（中文/英文/HTML `&nbsp;`/实体编码/GBK/主题里/订单号+金额+手机号干扰/8 位日期排除/超长数字排除/`postcode`/`decode` 不触发/中文紧贴数字/空与 None/bytes 输入/script&style 剔除…）；`EmailParsingTests` 9 条；`BuildPayloadTests` 5 条；`PollOnceTests` 11 条（`FakeIMAP` 桩按真实 `uid("search"/"fetch")` 形态：首次不回推、只推新邮件、不重复处理、重复 Message-ID 跳过、推送失败不推进游标并抛出、dry-run 不改状态、`PUSH_NO_CODE`、`SEARCH_UNSEEN` 开关、GBK 邮件、取信失败跳过）；`ConfigAndCliTests` 5 条 |
| `config.example.env` | 全量环境变量模板 + 注释（QQ/163 授权码、Gmail 应用专用密码、只读说明、POLL/STATE/PUSH_NO_CODE/SEARCH_UNSEEN/VERBOSE） |
| `README.md` | 行为说明、配置表、运行方式、systemd unit 完整示例、各邮箱授权码获取表、测试说明、FAQ |

### 根目录（部署）
| 文件 | 说明 |
|---|---|
| `Dockerfile` | 两阶段：`node:20-alpine AS console-build`（`npm ci --no-audit --no-fund` + `npm run build`）→ `python:3.12-slim AS runtime`（`ENV PYTHONDONTWRITEBYTECODE/PYTHONUNBUFFERED/PIP_NO_CACHE_DIR/UNOTIFY_DATA_DIR=/data/UNOTIFY_STATIC_DIR=/app/app/static`、`pip install .`、`useradd --uid 1000 app`、`COPY --from=console-build /src/console/dist/ ./app/static/`、`USER app`、`VOLUME ["/data"]`、`EXPOSE 8080`、`HEALTHCHECK`、`CMD uvicorn ... --proxy-headers --forwarded-allow-ips *`），与任务书 §3 逐字对齐 |
| `.dockerignore` | 任务书列出的全部条目 + `**/*.py[cod]`/`**/*.egg-info`/`**/.pytest_cache`/`.env.*`；**附加例外 `!server/README.md`**（原因见 §5 风险点 1） |
| `.env.example` | 8 个变量（`UNOTIFY_DOMAIN=notice.example.com`、`UNOTIFY_ADMIN_USERNAME=admin`、`UNOTIFY_ADMIN_PASSWORD=请改成强密码`、`RETENTION_DAYS=30`、`RATE_LIMIT_PER_MIN=60`、`MAX_BODY_BYTES=65536`、`CORS_ORIGINS=*`、`PUBLIC_BASE_URL=`）带中文注释 |

### `deploy/`
| 文件 | 说明 |
|---|---|
| `docker-compose.yml` | `server`（`build: {context: .., dockerfile: Dockerfile}`、`image: universal-notice:latest`、`restart: unless-stopped`、`environment` 用 `${VAR:-default}`、`volumes: [unotify-data:/data]`、`expose: ["8080"]`）+ `caddy`（`caddy:2-alpine`、`restart: unless-stopped`、`depends_on: [server]`、`UNOTIFY_DOMAIN: ${UNOTIFY_DOMAIN:?请先在 .env 设置 UNOTIFY_DOMAIN}`、`ports: 80/443/443udp`、挂载 `./Caddyfile:ro` + `caddy-data` + `caddy-config`）+ `volumes` 三者声明；含头部中文注释说明执行方式 |
| `Caddyfile` | `{$UNOTIFY_DOMAIN} { encode zstd gzip; reverse_proxy server:8080 }` |
| `unotify-server.service` | 裸机 systemd：`User=unotify`、`WorkingDirectory=/opt/unotify/server`、`EnvironmentFile=/etc/unotify.env`、`ExecStart=/opt/unotify/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080 --proxy-headers --forwarded-allow-ips=*`、`Restart=always` + 注释版安装步骤 |
| `unotify.env.example` | （额外补充，属于 `deploy/**`）裸机 `/etc/unotify.env` 的模板，`UNOTIFY_DATA_DIR=/var/lib/unotify` |
| `backup.sh` | bash：`DB_PATH DEST_DIR` 参数、`python3` + `sqlite3.Connection.backup()`（源库 `file:...?mode=ro` 只读 URI）在线热备份 + `PRAGMA integrity_check` 校验、命名 `unotify-YYYYmmdd-HHMMSS.db`、保留 14 天、输出路径与大小；**本机已实测**（见 §2） |

### `.github/workflows/ci.yml`
见 §3 逐项核对。

### 文档
| 文件 | 说明 |
|---|---|
| `docs/03-部署指南.md` | 前置条件、Docker Compose 全流程（clone→`.env`→`up -d --build`→`logs \| grep "INITIAL ADMIN PASSWORD"`→浏览器登录）、验证命令、裸机 systemd 全流程（venv、node 构建 console→`server/app/static`、`/etc/unotify.env`、unit、Caddy/Nginx 反代片段含 WebSocket 头与超时）、验证清单、备份（`backup.sh` + cron、Docker 热备份/冷备份整卷、恢复）、升级/回滚、日志、FAQ（域名未解析/证书失败、端口占用、防火墙与安全组、找不到 `INITIAL ADMIN PASSWORD`、SQLite 权限与 `database is locked`）、8 条安全提示 |
| `docs/04-接入指南.md` | 模型（Source→Token→`POST /api/v1/notify`）图与说明、控制台建来源拿 Token（只显示一次）、5 场景可复制示例（验证码 / API Key / AI 日报 Markdown 文件（unotify.py + heredoc curl）/ 周报 HTML（白名单标签与属性清单）/ 监控告警 dedup+ttl）、字段速查表、限额与错误码表（含 413/422/429 与 `Retry-After`）、Python SDK/CLI 表、各语言示例索引、ntfy 兼容（Header 风格 + JSON 风格 curl、响应示例、Apprise 等工具注意事项）、邮箱连接器配置与运行（`--once --dry-run`）、AI Agent 接入建议（CLI 当工具 / 直接 HTTP）、FAQ |
| `docs/05-小米澎湃OS设置指南.md` | 目标 HyperOS 1.0.47（Android 14）：不依赖 GMS / 不需要 MI Push 的说明；安装 APK（CI artifact）→ 允许未知来源 → 输入服务器地址 + 密码/6 位配对码 → 通知权限；应用信息页逐项（自启动、省电策略无限制、关闭暂停闲置应用活动、通知管理各开关与 4 个渠道、应用权限里锁屏显示/后台弹出界面/常驻通知/悬浮窗）；最近任务长按卡片点锁；电池（省电/超级省电、应用智能省电、电池优化不优化、自动任务）；App 设置页 HyperOS 指引逐项 + 保持后台连接；10 分钟验证清单（锁屏 10 分钟 / 重启 / 一键清理 / 飞行模式补拉 / 锁屏复制 / 收件箱 / 长时间）；7 类 FAQ（锁屏不亮、没声音、延迟、复制无效、系统更新重置、仍被杀（说明系统策略与 `since_seq` 补拉）、登录连接）；一页速查表 |

### 报告
- `workbuddy/reports/04-sdk-connectors-deploy-ci.md`（本文件）

**未触碰**：`server/`、`android/`、`console/`、`docs/01`、`docs/02`、`docs/06`、`docs/07`、`contracts/`、`workbuddy/tasks/`、根 `README.md`；未执行任何 `git add/commit/push`（`git status --short` 仅显示新增的未跟踪路径）。

---

## 2. 自检结果（真实输出摘要）

环境：Windows / Git Bash，`python` = Python 3.13.14，`node` v22.23.4，`go` 1.27.0；**本机无 Docker（未安装、未尝试）**。

### 2.1 SDK unittest（36 个，全部通过）

```
$ python -m unittest discover -s "E:\home\Universal Notice\Universal Notice\sdk\python" -p "test_*.py" -v
...（36 个用例全部 ok：CliTests 18 / ClientConvenienceTests 5 / ClientSendTests 5 / ErrorParsingTests 6 ...）
----------------------------------------------------------------------
Ran 36 tests in 4.826s

OK
```

### 2.2 连接器 unittest（57 个，全部通过）

```
$ python -m unittest discover -s "E:\home\Universal Notice\Universal Notice\connectors\mail_code_watch\tests" -p "test_*.py" -v
...（ExtractCodeTests 27 / EmailParsingTests 9 / BuildPayloadTests 5 / PollOnceTests 11 / ConfigAndCliTests 5 全部 ok）
----------------------------------------------------------------------
Ran 57 tests in 0.917s

OK
```

### 2.3 CLI `--help` 输出摘要

```
$ python sdk/python/unotify.py --help
usage: unotify.py [-h] [--url URL] [--token TOKEN] [--version] {send,ping,test} ...
万能通知 Universal Notice 命令行工具（单文件纯标准库）。用来源 Token 推送通知、自检 Token。
options: -h/--help, --url, --token, --version
子命令: send(推送一条通知) / ping(校验来源 Token 是否有效) / test(发送一条内置测试通知（Markdown + 验证码 123456）)
示例：set UNOTIFY_URL=... / set UNOTIFY_TOKEN=...；ping；send --title ... --format markdown --priority high --code 482913 --ttl 600；
      --body-file key.txt --format code --copy "复制 API Key=sk-xxxx" --json；--body-file report.md；--dedup-key disk-usage --ttl 3600；test
退出码：0 成功；1 网络错误或服务端返回非 2xx；2 命令行参数错误。
```
（`unotify.py send --help` 同样实测可输出 `--title/--body-file/--priority/--copy/--click/--ttl/--json` 全部参数说明；`test_cli_help` 用例内以子进程实跑断言。）

### 2.4 连接器 CLI 行为（手工实测）

```
$ python connectors/mail_code_watch/mail_watch.py --once --dry-run          # 无任何 IMAP/UNOTIFY 环境变量
✗ 配置缺失：IMAP_HOST, IMAP_USER, IMAP_PASS
  请参考 connectors/mail_code_watch/config.example.env 设置环境变量后再运行。
  提示：QQ 邮箱（imap.qq.com）/ 163 邮箱（imap.163.com）的 IMAP_PASS 是「授权码」而不是登录密码；Gmail（imap.gmail.com）需使用应用专用密码。
exit=2                                    （清晰报错，无 Traceback）

$ IMAP_HOST=127.0.0.1 IMAP_PORT=1 IMAP_USER=u@example.com IMAP_PASS=x \
  UNOTIFY_URL=https://notice.example.com UNOTIFY_TOKEN=uns_x STATE_PATH=/tmp/mw-test-state.db \
  python connectors/mail_code_watch/mail_watch.py --once --dry-run
✗ 运行失败：ConnectionRefusedError(10061, '由于目标计算机积极拒绝，无法连接。', None, 10061, None)
  请检查 IMAP_HOST/IMAP_PORT/IMAP_USER/IMAP_PASS（QQ、163 需用授权码；Gmail 需应用专用密码）以及邮箱是否开启 IMAP 服务、网络是否可达。
exit=1                                    （清晰报错，无 Traceback）

$ python connectors/mail_code_watch/mail_watch.py --help
输出 usage / 三个参数（--once/--dry-run/--verbose）/ 示例 / 环境变量清单（含 IMAP_PASS「授权码」提示）/ 首次运行与只读说明 / 退出码
```

### 2.5 CI / compose YAML 校验

任务书说本机无 PyYAML（用文本检查 + 确认缩进）。实际做法：在系统临时目录建了一个一次性 venv 安装 `pyyaml 6.0.5` 做**结构解析**（未改动项目或全局 Python 环境），再叠加文本检查：

```
OK .github/workflows/ci.yml -> ['name', True(on), 'concurrency', 'jobs']     # YAML 合法，on 键被 PyYAML 1.1 解析为 True（YAML 语义正常）
  on: {'push': {'branches': ['**']}, 'pull_request': None}
  concurrency: {'group': 'ci-${{ github.ref }}', 'cancel-in-progress': True}
  job server        | runs-on: ubuntu-latest | timeout: 20 | steps: 4   (checkout@v4 / setup-python@v5 3.12 cache pip + server/pyproject.toml / pip install -U pip + pip install -e ".[dev]" + pytest -q，working-directory=server)
  job sdk-connectors| runs-on: ubuntu-latest | timeout: 20 | steps: 4   (checkout@v4 / setup-python@v5 3.12 / 两条 unittest discover -v)
  job console       | runs-on: ubuntu-latest | timeout: 20 | steps: 4   (checkout@v4 / setup-node@v4 node 20 cache npm + console/package-lock.json / npm ci / npm run build，working-directory=console)
  job android       | runs-on: ubuntu-latest | timeout: 30 | steps: 5   (checkout@v4 / setup-java@v4 temurin 17 / gradle/actions/setup-gradle@v4 gradle-version 8.11.1 / gradle testDebugUnitTest assembleDebug --no-daemon / upload-artifact@v4 name=universal-notice-debug-apk path=android/app/build/outputs/apk/debug/*.apk retention-days=14 if-no-files-found=warn)
  job docker        | runs-on: ubuntu-latest | timeout: 20 | steps: 2   (checkout@v4 / docker build -t universal-notice:ci .)
OK deploy/docker-compose.yml -> ['services', 'volumes']
  service server | build {context: .., dockerfile: Dockerfile}, restart unless-stopped, 8 个 environment（${VAR:-default}）, volumes [unotify-data:/data], expose ["8080"]
  service caddy  | image caddy:2-alpine, restart unless-stopped, depends_on [server], UNOTIFY_DOMAIN ${UNOTIFY_DOMAIN:?…}, ports 80:80 / 443:443 / 443:443/udp, volumes ./Caddyfile:ro + caddy-data:/data + caddy-config:/config
  volumes: unotify-data / caddy-data / caddy-config
```

`head -20 .github/workflows/ci.yml` 输出正常（`name: CI` / `on:` push branches `"**"` + pull_request / `concurrency` / `jobs:` / `server:` 2 空格缩进）。

### 2.6 其它本机可做的检查

| 检查 | 结果 |
|---|---|
| `python -m py_compile` 四个 .py 文件 | `compile ok` |
| `node --check sdk/examples/send.mjs` | `mjs syntax ok` |
| `bash -n sdk/examples/send.sh`、`bash -n deploy/backup.sh` | 均 `syntax ok` |
| `cd sdk/examples && go build send.go` | 构建成功（产物写到临时目录并已删除，未留仓库） |
| `bash deploy/backup.sh <临时库> <临时目录>` 实测 | 用含 50 行 `messages` 的 WAL 模式库：`备份完成：…/unotify-20261227-230022.db（12K）`，恢复校验 `rows= 50`，exit 0；不存在的库 → `错误：找不到数据库文件 …` exit 1 |
| 仓库根残留检查 | 无 `mail_watch_state.db` / `*.db` 等生成物 |

---

## 3. CI 五个 job 逐项核对（对照任务书 §4）

| # | job 名（`jobs:` 键 / `name:`） | 任务书要求 | 实现 | 一致 |
|---|---|---|---|---|
| 1 | `server` | `actions/checkout@v4`；`setup-python@v5` 3.12 + `cache: pip` + `cache-dependency-path: server/pyproject.toml`；`working-directory: server`；`pip install -U pip`、`pip install -e ".[dev]"`、`pytest -q`；`timeout-minutes: 20` | 同左（`python -m pip install -U pip`；`run` 块写在 `defaults.run.working-directory: server` 下） | ✅ |
| 2 | `sdk-connectors` | `setup-python` 3.12；`python -m unittest discover -s sdk/python -p "test_*.py" -v`；`python -m unittest discover -s connectors/mail_code_watch/tests -p "test_*.py" -v`；20 分钟 | 同左（仓库根目录执行） | ✅ |
| 3 | `console` | `setup-node@v4` node 20 + `cache: npm` + `cache-dependency-path: console/package-lock.json`；`working-directory: console`；`npm ci`、`npm run build`；20 分钟 | 同左 | ✅ |
| 4 | `android` | `setup-java@v4` temurin 17；`gradle/actions/setup-gradle@v4` `gradle-version: "8.11.1"`；`working-directory: android`；`gradle testDebugUnitTest assembleDebug --no-daemon`；成功时 `upload-artifact@v4` 上传 `android/app/build/outputs/apk/debug/*.apk`（name `universal-notice-debug-apk`，retention-days 14，if-no-files-found warn）；30 分钟 | 同左（上传步骤带 `if: success()`） | ✅ |
| 5 | `docker` | `docker build -t universal-notice:ci .`；20 分钟 | 同左 | ✅ |
| 触发器 | `push`（所有分支）+ `pull_request`；`concurrency: {group: ci-${{ github.ref }}, cancel-in-progress: true}`；全部 `runs-on: ubuntu-latest` | `on.push.branches: ["**"]` + `pull_request:`；`concurrency` 同左 | ✅ |

---

## 4. 未验证项（本机无法验证，需 CI / 服务器 / 真机）

| 项 | 原因 | 建议验证方式 |
|---|---|---|
| `docker build -t universal-notice:ci .`（根 `Dockerfile` 两阶段） | 本机没有 Docker（按要求未安装） | 推 GitHub 后看 CI `docker` job；或在服务器 `docker compose --env-file .env -f deploy/docker-compose.yml up -d --build` |
| `deploy/docker-compose.yml` + `deploy/Caddyfile` 实跑（证书申请、反代、健康检查转 healthy、卷持久化） | 同上 | 按 `docs/03` §1 在一台有公网域名/80/443 的 Linux 上跑一遍；或 CI 绿后在预发机 `up -d` |
| 真实 IMAP 邮箱（QQ/163 授权码、Gmail 应用专用密码）的登录、`UID SEARCH`/`UID FETCH` 行为、只读不改已读 | 本机无可用邮箱授权码，禁止在测试里连真实邮箱 | 按 `connectors/mail_code_watch/README.md` §3 用 `--once --dry-run --verbose` 对真实邮箱试跑一轮 |
| 真实 ntfy 客户端（Apprise / n8n / Uptime Kuma 等）指向 `/api/v1/ntfy/<slug>` | 本机无这些工具，且各工具 ntfy 插件的路径/鉴权方式不同（已在 `docs/04` §6.3 写明注意事项） | 先按 `docs/04` §6.1/§6.2 的 curl 验证接口；再对工具 `--dry-run` |
| `unotify.py test/send/ping` 对**真实服务端**（`server/` 已由任务 01 产出） | 本机未起 FastAPI 服务（未安装服务端依赖）；SDK 已用同契约的 HTTP 桩全覆盖 | 按 `docs/06` §4 起本地 server 后跑 `UNOTIFY_URL=http://127.0.0.1:18080 UNOTIFY_TOKEN=uns_... python sdk/python/unotify.py test` |
| 连接器对**真实通知服务端**的端到端（推送→App 通知） | 同上 + 无真机 | 起 server 后：`UNOTIFY_URL=http://127.0.0.1:18080` + 真实邮箱 `--once`，看控制台收件箱 |
| Android APK 安装与 HyperOS 1.0.47 真机保活 / 锁屏复制 | 本机无 JDK17/Android SDK/真机；`docs/05` 的菜单名基于 HyperOS 1.0.x 通用路径 + 任务书 §5 要求，个别小版本可能叫法不同（文中已给搜索关键词与"有则开"表述） | CI `android` job 出 APK 后按 `docs/05` §6 逐项走验证清单 |
| 自检命令原文是 PowerShell（`& python ...`） | 本会话为 Git Bash | 命令等价（`python -m unittest discover -s <绝对路径> -p "test_*.py" -v`），已用绝对路径实跑通过 |

---

## 5. 风险点 / 给验收人的提示

1. **`.dockerignore` 与 `server/pyproject.toml` 的冲突（已处理，需知会）**：任务书要求 `.dockerignore` 含 `*.md`，但任务 01 的 `server/pyproject.toml` 有 `readme = "README.md"`。如果 `server/README.md` 被排除、`COPY server/ ./` 后镜像里没有这个文件，`pip install --no-cache-dir .` 会直接失败。因此在 `.dockerignore` 末尾加了例外 **`!server/README.md`**（其余 `*.md` 仍全部忽略），并加了注释说明。`console/package-lock.json`、`server/pyproject.toml`、`server/app/schema.sql`、`server/app/static/.gitkeep` 均未被排除。若后续任务 01 改了 pyproject 不再引用 README，这个例外也可删。
2. **`docker-compose.yml` 里额外加了 `image: universal-notice:latest`**（任务书未列）：让本地构建出的镜像有固定名字，便于 `docker images` 识别与回滚；不影响 `build:` 语义。
3. **compose 项目名 → 卷名**：compose 文件在 `deploy/` 下，默认项目名为 `deploy`，所以实际卷名可能是 `deploy_unotify-data` / `deploy_caddy-data`；`docs/03` §4 已写明用 `docker volume ls | grep unotify-data` 确认，不硬编码卷名。
4. **连接器 `extract_code` 相对任务书描述的良性扩展**（都更宽松/更准，不影响任务书列出的规则，且测试已覆盖）：
   - 英文关键词后允许 `is/are/was`（否则 `Your passcode is 4829` 这类 4 位码会漏，6 位靠裸 6 位兜底才碰巧命中）；
   - 字母数字码要求"至少含一位数字"（避免把 `Your code is valid…` 里的 `valid` 当验证码）；
   - 中/英文关键词额外加了 `安全码`、`verification number`；英文关键词带 `(?<![A-Za-z])…(?![A-Za-z])` 边界（避免 `postcode`/`decode` 误触发）；
   - 8 位纯数字若形如合法 `YYYYMMDD` 日期则跳过；`{4,8}` 后带 `(?![0-9A-Za-z])`，10 位手机号/超长订单号不会被截取成 8 位。
5. **`SEARCH_UNSEEN` 语义**：实现为「`UID last+1:*` 的结果 ∪ `UNSEEN` 中 `uid > last_uid` 的邮件」，而不是把 `UNSEEN` 当作唯一条件 —— 这样即使用户抢先在其他设备读了新邮件也不会漏推（与任务书"用 UID 追踪而不是依赖 UNSEEN"一致）；`=0` 时只发 `UID n:*` 一条查询。测试 `test_search_unseen_union_and_disabled` 断言了两种模式实际发出的 SEARCH 条件。
6. **无验证码邮件**：`PUSH_NO_CODE=1` 时才推摘要；其 `ttl_seconds` 任务书未规定，实现取 `3600`（验证码消息按任务书 `900`），已在 README 写明。
7. **连接器推送失败的处理**：`poll_once` 记录日志后**抛出** `NotifyError`（不推进该封的 `last_uid`），常驻模式 catch 后等下个 `POLL_SECONDS` 重试；`--once` 模式退出码 1。这样不会静默丢邮件。
8. **`--copy` 解析**：按**第一个 `=`** 切分「标签=值」，因此值里含 `=`（base64 的 `==`、`sk-abc=def`）没问题；值本身以 `=` 开头时用 `--copy "=原始值"` 强制当值。`sdk/README.md` 与 `docs/04` 已写明。
9. **`unotify.py` 的 `send_code` 多了可选 `ttl_seconds=600` 参数**（任务书签名 `send_code(code, title="验证码", source_hint=None)`，按位置/关键字原样调用完全兼容）。
10. **`docs/04` 中 Apprise 的部分写得保守**：本服务 ntfy 路径是 `/api/v1/ntfy/{slug}` 而 ntfy 客户端默认打 `/topic`，且鉴权用 Bearer Token 而非 Basic，能否直连取决于工具版本；文档建议先 curl 验证、必要时反代重写或直接走 `/api/v1/notify` 自定义 Webhook，**未声称"Apprise 一定开箱即用"**，避免误导。
11. **CI 的 `on.push.branches: ["**"]`**：等价于"所有分支 push"（GitHub 文档要求 `**` 加引号，否则 YAML 会把 `*` 当别名；这里已加引号，PyYAML 解析为字符串 `'**'`）。
12. **CI 里 `android` job 的 `if: success()`** 保证只在构建成功时尝试上传；`if-no-files-found: warn` 符合任务书，但如果产物路径与任务 02 的实际输出不一致，CI 会给出 warning 而不是失败——验收时可留意 `android` job 日志里是否真的找到 `app-debug.apk`。
13. **`docs/03` 的 Docker 热备份命令**用 `docker compose exec -T server python -c ...`（镜像里没有 `deploy/backup.sh`，也没有 `sqlite3` CLI），因此没有让用户在宿主机对容器里的 `/data` 直接跑 `backup.sh`；`backup.sh` 是给裸机 `/var/lib/unotify/unotify.db` 用的，同时也可在任意装了 python3 的机器上对拷出来的 `.db` 做二次备份。
14. **`docs/05` 的菜单名**基于 HyperOS 1.0.x 的通用路径（设置→应用→应用管理→自启动/省电策略/通知管理/应用权限）+ 任务书列出的项；不同小版本个别名称（如「暂停闲置应用活动」「常驻通知」「后台弹出界面」）可能不存在或叫法不同，文档已统一写成"没看到就跳过/以搜索关键词为准"，验收时按真机实际文案为准即可。
15. **未安装服务端依赖做联调**：任务书未要求，且 `server/` 是任务 01 的写入范围；SDK 测试用的是严格按契约的本地 HTTP 桩（校验请求形状 + 错误体），能覆盖 SDK 自身正确性，但真实联调仍建议按 `docs/06` §4 起本地 server 跑一遍 `unotify.py test / send / ping`。
