# 01-server-core 交付报告

- 状态：完成（本机已安装依赖，pytest 全绿，uvicorn 冒烟通过）

## 改动文件清单

全部新增，仅落在 `server/` 与 `workbuddy/reports/01-server-core.md`（未改 `docs/`、`contracts/`、根 `README.md` 或其他目录，未执行任何 git 写操作）。

```
server/
├── pyproject.toml                # 包名 unotify-server 1.0.0，python>=3.11，运行/开发依赖与任务书一致，setuptools 打包
├── README.md                     # 运行/测试说明（辅助文档，任务书树未列）
├── app/
│   ├── __init__.py               # __version__ = "1.0.0", APP_NAME
│   ├── main.py                   # create_app(settings=None) 工厂 + app = create_app()；lifespan/建表/管理员/清理任务/中间件/异常处理/静态托管/CORS
│   ├── config.py                 # Settings（dataclass），from_env() 读取契约 §7 全部 UNOTIFY_* 变量
│   ├── db.py                     # Database：单 aiosqlite 连接 + asyncio.Lock、WAL/foreign_keys/busy_timeout、schema 初始化、user_version、查询/写入辅助、UTC 时间辅助
│   ├── schema.sql                # 契约 §2 建表语句（原样）
│   ├── security.py               # un_/uns_ Token、sha256、PBKDF2-SHA256(200000)、6 位配对码、16 位随机管理员密码、ULID（Crockford Base32，毫秒单调）
│   ├── sanitize.py               # nh3.clean 白名单（tags/attributes/url_schemes/link_rel/clean_content_tags/url_relative=deny）
│   ├── ratelimit.py              # SlidingWindowLimiter（内存滑动窗口，allow/peek/record/reset）
│   ├── models.py                 # Pydantic v2 全部请求/响应模型（对齐 openapi.json）+ priority 归一化 + http/https URL 校验
│   ├── auth.py                   # get_current_session / get_optional_session / get_source(=authenticate_source) / resolve_session / SourceContext
│   ├── ws.py                     # ConnectionManager（每连接 Queue(100)+writer task，10s 发送超时，异常/队列满丢弃关闭）+ /api/v1/ws
│   ├── cleanup.py                # cleanup_expired / cleanup_loop（启动先跑一次，之后每 3600s）
│   ├── errors.py                 # ApiError + 契约错误体 + pydantic ValidationError 摘要（辅助模块，任务书树未列）
│   ├── services.py               # 公共推送 service（normalize_payload / push_message / 消息序列化 / MESSAGE_SELECT）（辅助模块，任务书树未列）
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth.py               # /auth/login, /pair, /logout, /me, /password, /pairing-code
│   │   ├── sources.py            # /sources CRUD, /sources/{id}/rotate-token, slug 生成与 -2/-3
│   │   ├── notify.py             # /notify, /notify/ping, /ntfy/{topic}（Header 风格 + JSON 风格，复用 services.push_message）
│   │   └── messages.py           # /messages 列表（分页/过滤/搜索/after_seq）、/{id}、/read、/unread、/read-all、DELETE
│   └── static/.gitkeep
└── tests/
    ├── conftest.py               # tmp DB app/client/api fixture；admin/testpass123；RATE_LIMIT_PER_MIN=3、MAX_BODY_BYTES=2048；make_source/push/ntfy 辅助
    ├── test_auth.py              # 26 项：healthz/根路径/nosniff/CORS/登录/401/429/me/logout/password（旧密码错 422、过短 422、保留当前会话吊销其它）/pairing（成功、复用、过期 410、5 次错误作废、覆盖旧码）、ULID、PBKDF2、Token 辅助、Settings.from_env、静态托管 SPA
    ├── test_sources.py           # 12 项：鉴权、创建（明文 token 一次）、默认值、slug 生成/去重/截断/src 回退、409、校验 422、优先级归一化、GET/PATCH/DELETE、rotate-token、级联删除
    ├── test_notify.py            # 19 项：ping、X-Source-Token、停用 403、201 新建、默认优先级、自动 copy 动作、HTML 清洗、21 种 422 用例、413、dedup 原地更新/过期不命中、ttl、429 与"鉴权→限流→校验"顺序
    ├── test_ntfy.py              # 15 项：Header 全字段（含 UTF-8 中文 Title/Actions）、默认值、Priority 数字/名称/非法回退、Markdown 变体、Actions 容错/上限 3、Click 非法忽略、JSON 风格、422、404、token 必须匹配 topic、401/403、413、与 /notify 共享限流
    ├── test_messages.py          # 13 项：默认 DESC、limit/before_seq 分页、has_more、after_seq 升序且忽略 before_seq、source/unread 过滤、q 搜索与 %/_ 转义、详情 404、read 幂等、unread、read-all（带/不带 source_id、无 body）、DELETE
    ├── test_ws.py                # 11 项：hello/sync_complete/ping-pong/ack/坏帧 error、?token=、Header 优先、4401（无 token/坏 token/来源 token/已吊销）、since_seq 回放升序、since_seq=0 全量、message/message_update/message_delete 广播、多连接扇出、ntfy 广播、删除来源广播、服务端 ping + 空闲 3×interval 关闭 1001、客户端帧保活
    └── test_cleanup.py           # 9 项：schema/WAL/foreign_keys/user_version/幂等、初始管理员哈希、随机密码日志仅一次、过期+保留期清理计数、retention=0、边界、notify 后自动清理、后台循环
```

依赖安装（本机真实执行，默认 PyPI 源，未用镜像）：

```
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip          -> Successfully installed pip-26.3.1
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"     -> Successfully installed aiosqlite-0.22.1 fastapi-0.169.0
     nh3-0.3.8 pydantic-2.14.4 pytest-8.4.2 pytest-asyncio-0.26.0 httpx-0.29.0 starlette-1.11.2
     uvicorn-0.58.0 websockets-17.4 unotify-server-1.0.0 (+传递依赖)
```

（本机 Python 3.13.14，满足 `requires-python >= 3.11`。）

## 自检结果

### pytest

命令（在 `E:\home\Universal Notice\Universal Notice\server` 下）：

```
.\.venv\Scripts\python.exe -m pytest -q
```

最终一次运行输出（原样）：

```
........................................................................ [ 68%]
.................................                                        [100%]
=============================== warnings summary ===============================
tests\test_ws.py:8
  ...\site-packages\... StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
105 passed, 1 warning in 47.61s (0:00:47)
```

按文件用例数：`test_auth.py 26`、`test_sources.py 12`、`test_notify.py 19`、`test_ntfy.py 15`、`test_messages.py 13`、`test_ws.py 11`、`test_cleanup.py 9`（合计 105）。唯一的 warning 来自环境里 starlette 1.11.2 对 TestClient 搭配 httpx 的弃用提示，不影响功能。

### 手动冒烟（真实 uvicorn 进程，127.0.0.1:18080）

```
SMOKE=%TEMP%/unotify-smoke; UNOTIFY_DATA_DIR=%TEMP%/unotify-smoke UNOTIFY_ADMIN_PASSWORD=testpass123
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 18080
curl.exe -s http://127.0.0.1:18080/healthz
```

实际输出摘要：

```
GET /healthz -> 200 {"status":"ok","version":"1.0.0","time":"2026-12-27T15:14:26Z"}
GET /        -> {"name":"Universal Notice","version":"1.0.0","message":"console not built"}
POST /api/v1/auth/login -> 200 (un_ token)
GET  /api/v1/auth/me -> 200 {"id":1,"username":"admin","server_version":"1.0.0","ws_path":"/api/v1/ws"}
POST /api/v1/sources -> 201 {"id":1,"slug":"smoke","name":"smoke","icon":"🔔","color":"#3B82F6","default_priority":4,"enabled":true,"token_prefix":"uns_yR_f7Q",...}
GET  /api/v1/notify/ping -> 200 ok=true
POST /api/v1/notify (html + code + dedup_key) -> 201 {"id":"01MAW13X9B4G5T1TNJ1ZN6TJ3Y","seq":1,...,"updated":false}
POST /api/v1/notify (同 dedup_key) -> 200 updated=true
POST /api/v1/ntfy/smoke (Title/Priority/Tags) -> 200 {"id":"01MAW13XARR05H3ESNCD07XZYJ","time":1798384514,"event":"message","topic":"smoke","title":"T","message":"from ntfy","priority":4,"tags":["a","b"]}
GET  /api/v1/messages -> 200 2 条，latest_seq=2
DELETE /api/v1/messages/{id} -> 204；再次 GET -> 1 条
WS  ws://127.0.0.1:18080/api/v1/ws (Header Bearer) -> hello {"server_version":"1.0.0","latest_seq":2,"ping_interval":25}
      -> 回放 message(seq=2) -> sync_complete -> 客户端 ping 得到 pong
WS  ?token=un_bad -> 服务端 close code 4401
```

另用 `python -c` 以未设置 `UNOTIFY_ADMIN_PASSWORD` 的全新数据目录启动一次 lifespan，stderr 打印一次且仅一次：`INITIAL ADMIN PASSWORD: 3L0pZDJWs2zp3iZh`（16 位）；同一数据目录第二次启动不再打印（pytest 中 `test_generated_admin_password_is_logged_exactly_once` 同样覆盖）。

冒烟进程已停止，端口 18080 已释放，`%TEMP%\unotify-smoke*` 临时目录已删除；仓库内未生成 `server/data/`，也未留下半截文件。

## 与契约的偏差

按任务书"有则逐条说明"，以下均为**实现层面的取舍/补充**（未改动任何契约文件），无接口路径、字段、错误码层面的偏离：

1. **新增两个辅助模块**：`app/errors.py`（统一错误体 / ApiError / pydantic 错误摘要）与 `app/services.py`（`/notify` 与 `/ntfy` 共用的落库 + 广播 + 清理 service，任务书 §2.6 要求"抽公共 service 函数"），以及 `server/README.md`；均位于 `server/` 内，不影响交付物树中其它文件。
2. **`token_prefix` 长度取 10**：契约 §1.2 文字写"前 8 位（如 `uns_a1B2c3`）"，但 §2 `sessions.token_prefix` 注释"前 10 位"与任务书 §2.2"前 10 个字符（如 `un_abcd123`）"一致；按任务书取 `token[:10]`。
3. **dedup 更新的 `expires_at`**：契约只说"原地更新、刷新内容与 updated_at、read_at 清空"。实现为每次推送都按本次 `ttl_seconds` 重新计算 `expires_at`（本次未带 `ttl_seconds` 则置空，回到"按保留期"），而不是沿用旧值。
4. **清理时机**：按任务书"插入后执行一次清理"，仅新建插入（`updated=false`）后执行 `cleanup_expired`，dedup 原地更新后不额外执行。
5. **配对码尝试次数语义**：`pairing_codes` 只存 `code_hash`，提交的错误码无法定位具体行；因此实现为——命中行但已用 → 400 `pairing_invalid`（不累加）；命中行但已过期 → `attempts+1` 且 410 `pairing_expired`；命中行 `attempts>=5` → 400 `pairing_invalid`；提交的 6 位码不匹配任何行（"错一次"）→ 把最新一条未使用配对码的 `attempts+1` 并返回 400 `pairing_invalid`。这样"同一 code 输错 5 次作废"在单用户场景下与契约 §1.4 一致（5 次错码后即使提交正确码也返回 400）。创建新配对码时删除该用户旧码及所有已过期码。
6. **ntfy 的 `{topic}` 与 Token 必须属于同一来源**：slug 不存在 → 404 `not_found`；token 不是来源 token → 401；token 有效但不是该 topic 的来源 → 403 `forbidden`；来源停用 → 403。契约未描述跨来源发布，出于安全按"同源"收紧。
7. **ntfy Header 的 UTF-8 解码**：ASGI 把 header 字节按 latin-1 暴露，对 `Title/Tags/Actions/Markdown/Click/Priority` 统一做 latin-1→UTF-8 还原（失败保留原值），使 `Title: 备份完成` 这类中文 Header（curl 直接发 UTF-8 字节）能得到正确中文；纯 ASCII 行为不变。
8. **ntfy 的容错策略**：Header 风格里 `Priority` 非法 → 回落到来源 `default_priority`；`Click` 非 http/https → 忽略（`click_url=null`）；`Actions` 项解析失败/动作未知/open 值非 http(s) → 忽略该项（契约明确要求），最多取前 3 项，label 截 20、value 截 1024；`Tags` 去空、每个截 24、最多 10；`Title` 截 120。JSON 风格里 `priority` 非法、`click` 非 http(s)、缺 `message` → 422 `validation_error`（JSON 字段可校验，从严）。
9. **限流 key 与反代**：来源限流 key = `src:{source_id}`（`/notify` 与 `/ntfy` 共用同一桶）；登录失败限流与契约 §3.6 的会话 300 次/分钟/IP 均按 `request.client.host` 计数，未解析 `X-Forwarded-For`（Caddy 反代后所有请求会归到反代地址；如需按真实客户端 IP 限流，需后续加信任代理解析）。
10. **`DELETE /api/v1/sources/{id}` 额外广播**：级联删除后对每条被删消息广播 `message_delete`（契约只要求级联删消息；额外广播便于已连接客户端同步列表）。
11. **WS 回放与实时流的顺序**：连接注册进 hub 之后立即回放；若某条新消息恰好在"读回放"与"发 sync_complete"之间落库，可能既出现在回放帧又被实时广播一次（客户端按 `seq` 去重即可），换取的是**不丢消息**；未做"先暂停广播再回放"的严格屏障。
12. **WS 关闭码**：鉴权失败 `4401`、空闲超时 `1001`（按契约/ws-protocol）；单连接发送超时/发送异常/发送队列满（100 条）时服务端移除该连接并以 `1011` 关闭（契约未指定具体码）。
13. **`after_seq` 补拉的上限**：实现为 `min(limit, 200)`，而 `limit` 参数本身按 openapi 校验为 1–100 且默认 30，所以单次补拉实际最多 100 条（与契约"limit 1–100"和"after_seq 最多 200 条"同时兼容；客户端可循环补拉）。
14. **非契约里的 HTTP 状态错误码映射**：未注册路由/405 等经统一异常处理输出契约错误体（404→`not_found`，405/400→`bad_request`，未知异常→500 `internal_error`）。
15. **`UNOTIFY_STATIC_DIR` 相对路径解析**：绝对路径原样使用；相对路径按"服务端根（`server/`）"解析（默认 `app/static` → `server/app/static`），若不存在再退回 `<server>/app/<dir>`，用于同时兼容"相对 app/ 目录"与"默认 app/static"两种写法。
16. **改密时旧密码错误返回 422 而不是 401**：`POST /api/v1/auth/password` 的 401 只保留给"会话 Token 无效/已吊销"；旧密码不匹配属于请求体校验失败，返回 `422 validation_error`（`details: {"field": "old_password"}`），新密码不足 8 位同样是 422。这样与契约 §3 开头"校验失败返回 422 validation_error；session 失效返回 401"一致，也避免控制台的全局 401 登出逻辑因用户输错旧密码而把会话踢掉（任务 03 报告提到的联调关注点）。

## 未验证/风险点

- **未在 Docker 中运行**（本机无 Docker 验证步骤，属任务 04 范围）；`uvicorn app.main:app` 已在本机 Python 3.13 实测可用。
- **未用真实 `console/dist` 构建产物验证静态托管**：用临时目录（`index.html` + `assets/app.js`）自动化测试了 `/`、`/assets/*`、SPA 回退、`/api/*` 不被回退吞掉；真实控制台产物未接入时 `/` 返回 `console not built` JSON。
- **限流器为单进程内存态**：多 worker / 多实例部署时各自计数，不共享（契约 §3.6 本身写明"单进程"）；且 `X-Forwarded-For` 未解析（见偏差 9）。
- **WS 慢消费者分支（队列满 100 → 丢弃连接、发送超时 10s → 关闭）**仅通过代码路径实现，没有自动化用例构造真实的"队列溢出/阻塞写"场景（TestClient 会把出站帧无限缓存，不易复现）；单连接发送异常/断开路径由多个 WS 用例间接覆盖。
- **WS 空闲超时**依赖 `3 × ping_interval`；测试把 `ws_ping_seconds` 设为 1（约 3 秒完成），默认 25 → 75 秒的行为未在测试里等待验证（逻辑同一条路径）。
- **时间为秒级字符串**（`%Y-%m-%dT%H:%M:%SZ`）：同一秒内多条消息的先后以 `seq` 为准；`updated_at` 可能与 `created_at` 相同（测试用 `>=` 断言）。
- **`max_length` 以 Python 字符计**：`title ≤ 120 字符`、`icon ≤ 8 字符`、`tags` 每个 ≤ 24 字符按 Unicode 码点计数（emoji 计 1），与契约"字符"表述一致；`body` 上限按 UTF-8 字节计（已用中文字符测试）。
- **依赖版本取满足区间的最新版**：fastapi 0.169.0 / starlette 1.11.2 / pydantic 2.14.4 / nh3 0.3.8 / uvicorn 0.58.0 等（均在任务书允许的区间内）；`nh3 0.3.x` 要求 `link_rel` 与 `attributes` 里的 `rel` 不能同时出现，因此 `rel` 只由 `link_rel="noopener noreferrer"` 强制注入。
- 本机只验证了 Windows + Python 3.13；代码未使用任何 POSIX 专有模块（`os.urandom`/`pathlib`/`asyncio`），Linux 理论上一致但未实跑。

## 给验收人的提示

- 复现命令（在 `server/` 下）：`.\.venv\Scripts\python.exe -m pip install -e ".[dev]"` → `.\.venv\Scripts\python.exe -m pytest -q`；当前结果 `105 passed`。
- `tests/conftest.py` 的测试配置：临时目录 SQLite、`admin / testpass123`（预置管理员由 lifespan 用 `UNOTIFY_ADMIN_PASSWORD` 创建）、**`rate_limit_per_min=3`**、**`max_body_bytes=2048`**、`retention_days=30`、`pairing_ttl_seconds=300`、`ws_ping_seconds=25`。
- `push` / `ntfy` 两个测试辅助函数在每次调用前会 `reset_all()` 清空限流窗口，方便连续造数据；**限流相关用例（`test_notify_rate_limit_*`、`test_ntfy_shares_rate_limit_with_notify`）直接调 `client.post`**，不经过辅助函数，因此 3 次后第 4 次必得 429 + `Retry-After`。
- `pytest-asyncio` 用 `asyncio_mode = "auto"`（配置在 `server/pyproject.toml`）；REST 用例走 `httpx.ASGITransport` + 手动 `app.router.lifespan_context`，WS 用例（`tests/test_ws.py`）用同步 `starlette.testclient.TestClient`（starlette 1.11.2 会打印一条 httpx 弃用 warning，属预期）。
- `test_ws_server_pings_and_idle_timeout_closes_1001` 与 `test_ws_client_frames_keep_connection_alive` 把 `ws_ping_seconds` 设为 1，整套跑完约 50–80 秒（这两条各耗时约 3 秒；最近两次完整运行为 49.7s 与 47.6s）。
- 手工冒烟注意端口占用：`UNOTIFY_DATA_DIR=%TEMP%\unotify-smoke` + `UNOTIFY_ADMIN_PASSWORD=testpass123`，`uvicorn app.main:app --port 18080`；冒烟后记得结束进程并删除 `%TEMP%\unotify-smoke`（本次已清理，18080 端口空闲）。
- 如需看"随机初始管理员密码"日志：不设 `UNOTIFY_ADMIN_PASSWORD`、指向空数据目录启动，stderr 会出现一次 `INITIAL ADMIN PASSWORD: <16 位>`（通过 Python `logging` 的 `unotify.main` logger WARNING 输出；未设置 handlers 时会由 lastResort 打到 stderr）。
- 与控制台联调：`POST /api/v1/auth/password` 在旧密码错误/新密码过短时返回 **422 `validation_error`**（不会触发控制台"收到 401 清 token 跳登录"的分支）；401 仅表示会话无效/已吊销。
- `server/.venv`、`.pytest_cache`、`unotify_server.egg-info` 为本地安装/测试产物，均已被根 `.gitignore` 忽略，未提交、未执行 git 操作。
