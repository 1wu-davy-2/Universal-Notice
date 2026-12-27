# 任务 01 · 服务端核心（FastAPI + SQLite + WebSocket）

> 你是 WorkBuddy 执行者。本任务是「万能通知 Universal Notice」项目的后端。**请先完整读完本文件，再读下面列出的契约文件，然后动手。**

## 0. 工作目录与必读

- 仓库根目录：`E:\home\Universal Notice\Universal Notice`（下称 `<根>`）
- 必读（只读，不得修改）：
  - `<根>\docs\02-架构与接口契约.md`（**唯一权威规格**）
  - `<根>\contracts\openapi.json`（路径/字段/枚举）
  - `<根>\contracts\ws-protocol.md`（WebSocket 协议）
- 本任务**只能写**：`<根>\server\**` 和 `<根>\workbuddy\reports\01-server-core.md`
- **禁止**：改其它目录 / `docs/` / `contracts/` / 根 `README.md`；`git add/commit/push`；改系统环境；删除他人文件。

## 1. 交付物（全部在 `<根>\server\` 下）

```
server/
├── pyproject.toml          # 包名 unotify-server，版本 1.0.0；python>=3.11
├── app/
│   ├── __init__.py
│   ├── main.py             # create_app(settings=None) 工厂 + app = create_app()
│   ├── config.py           # Settings（读环境变量，见契约 §7）
│   ├── db.py               # aiosqlite 连接、schema 初始化、user_version、查询/写入辅助
│   ├── schema.sql          # 契约 §2 建表语句（原样实现）
│   ├── security.py         # Token 生成/哈希、PBKDF2 密码哈希、ULID 生成
│   ├── sanitize.py         # HTML 白名单清洗（nh3）
│   ├── ratelimit.py        # 滑动窗口内存限流
│   ├── models.py           # Pydantic v2 请求/响应模型（以 openapi.json 为蓝本）
│   ├── auth.py             # 依赖：get_current_session / get_source / 可选 session
│   ├── ws.py               # ConnectionManager + /api/v1/ws 路由
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth.py         # /auth/*
│   │   ├── sources.py      # /sources/*
│   │   ├── notify.py       # /notify, /notify/ping, /ntfy/{topic}
│   │   └── messages.py     # /messages/*
│   ├── cleanup.py          # 过期/保留期清理（启动后台任务 + 每次 notify 后执行）
│   └── static/.gitkeep     # 控制台构建产物由 Docker 拷贝到这里；为空时 / 返回 JSON 提示
└── tests/
    ├── conftest.py         # 临时 DB 的 app/client fixture；设置小限流值；预置管理员 admin/testpass123
    ├── test_auth.py
    ├── test_sources.py
    ├── test_notify.py
    ├── test_ntfy.py
    ├── test_messages.py
    ├── test_ws.py
    └── test_cleanup.py
```

依赖（`pyproject.toml`，只允许这些 + 传递依赖）：
- 运行：`fastapi>=0.115,<1`、`uvicorn[standard]>=0.32,<1`、`aiosqlite>=0.20,<1`、`pydantic>=2.9,<3`、`nh3>=0.2.18,<1`
- 开发：`pytest>=8,<9`、`pytest-asyncio>=0.24,<1`、`httpx>=0.27,<1`
- 打包：`[build-system] setuptools`；`[tool.setuptools.packages.find] include = ["app*"]`，确保 `pip install -e .` 后 `uvicorn app.main:app` 可用。

## 2. 功能要求（逐条实现，验收会逐条测）

### 2.1 启动与配置
- `Settings` 从环境变量读取契约 §7 全部变量（带默认值）。`create_app(settings: Settings | None = None)` 便于测试注入。
- 启动（lifespan）：建表 → 若无用户则按 `UNOTIFY_ADMIN_USERNAME`/`UNOTIFY_ADMIN_PASSWORD` 建管理员；密码未设置则生成 16 位随机密码并在日志打印 `INITIAL ADMIN PASSWORD: <pwd>`（只打印一次）→ 启动清理后台任务（每 3600s）→ 关闭时取消。
- `GET /healthz`：无鉴权，返回契约格式（`version` 固定 `1.0.0`）。
- 所有 `/api/*` 响应加 `X-Content-Type-Options: nosniff`。
- 静态托管：若 `UNOTIFY_STATIC_DIR`（相对 `app/` 目录解析，默认 `app/static`）存在 `index.html`：挂载 `/assets` 静态目录；其它非 `/api/*`、非 `/healthz`、非 `/docs`、非 `/openapi.json` 的 GET 返回 `index.html`（SPA 回退）。否则 `GET /` 返回 `{"name":"Universal Notice","version":"1.0.0","message":"console not built"}`。
- CORS：按 `UNOTIFY_CORS_ORIGINS`（默认 `*`）。

### 2.2 安全与 Token（`security.py`）
- 会话 Token：`un_` + `secrets.token_urlsafe(32)`；来源 Token：`uns_` + 同法；存库只存 `sha256(token).hexdigest()`；`token_prefix` = 前 10 个字符（如 `un_abcd123`）。
- 密码哈希：`pbkdf2_sha256$<iter=200000>$<salt_b64>$<hash_b64>`（`hashlib.pbkdf2_hmac('sha256')` + `hmac.compare_digest`）。
- ULID：26 位 Crockford Base32；48bit 毫秒时间 + 80bit 随机（同毫秒内单调递增）；不引依赖。
- 鉴权依赖：`Authorization: Bearer <token>`（来源接口额外接受 `X-Source-Token`）。session 查询要校验 `revoked_at IS NULL` 并更新 `last_seen_at`；来源要校验 `enabled=1`（停用 → 403 `forbidden`）。

### 2.3 认证接口（契约 §3.1）
- `login`（错用户名/密码统一 401；同一 IP 登录失败 5 次/分钟 → 429 + `Retry-After`）、`logout`、`me`、`password`（校验旧密码；新密码 ≥8 位；吊销该用户其它会话）、`pairing-code`（6 位数字，`secrets.randbelow`，存 `sha256(code)`；5 分钟有效；覆盖旧码）、`pair`（校验未用、未过期、尝试次数 <5；错一次 `attempts+1`；成功后 `used_at`；`device_name` 写入 session）。
- 配对码过期返回 410 `pairing_expired`；错误/已用/次数超限返回 400 `pairing_invalid`。

### 2.4 来源（契约 §3.2）
- 列表不返回 token；创建返回明文 `token` 一次；`slug` 省略时由 name 生成（`re.sub(r'[^a-z0-9]+','-', name.lower()).strip('-')`，空则 `src`，截断 32，冲突加 `-2`/`-3`；显式传入重复 slug → 409 `{"error":{"code":"validation_error",...}}`）。
- 校验：name 1–40；icon ≤8 字符；color `^#[0-9A-Fa-f]{6}$`；priority 名称或 1–5 都接受并归一化为 int。
- `PATCH` 只更新传入字段；`DELETE` 级联删消息；`rotate-token` 返回新明文并替换哈希/前缀。

### 2.5 推送 `/api/v1/notify`（契约 §3.3，重点）
- 来源 Token 鉴权；限流（key = 来源 id，默认 60 次/分钟；滑动窗口 60s；超限 429 + `Retry-After`）。
- 校验顺序：token/来源 → 限流 → pydantic 校验 → 正文大小（UTF-8 字节 > `UNOTIFY_MAX_BODY_BYTES` → 413 `payload_too_large`）→ 落库。
- `title`+`body` 至少一个非空；`format=html` 用 `nh3.clean` 白名单清洗后存 `body`；`code` 非空且无 copy 动作时自动追加 `{"type":"copy","label":"复制验证码","value":code}`；`click_url`/`open` 动作只允许 `http`/`https`；`dedup_key` 命中同来源未过期消息则**原地更新**（保留 id/seq/created_at，清空 `read_at`，返回 200 `updated:true`，WS 广播 `message_update`），否则插入（201 `updated:false`，WS 广播 `message`）。
- `ttl_seconds` → `expires_at = now + ttl`。
- 插入后执行一次清理（过期+保留期）。
- `/api/v1/notify/ping`（来源 Token）返回 `{"ok":true,"source":Source}`。
- Message 输出结构严格按契约 §3.5（`source` 内嵌对象、`tags`/`actions` 反序列化为数组、时间带 `Z`）。

### 2.6 ntfy 兼容 `/api/v1/ntfy/{topic}`（契约 §3.4）
- `topic` = 来源 `slug`，不存在 → 404；来源 Token 鉴权。
- Header 风格：`Title`、`Priority`（名称或 1–5）、`Tags`（逗号分隔，去空）、`Markdown`（yes/1/true → format=markdown，否则 text）、`Click`、`Actions`（`;` 分隔多项，每项 `action, label, value`，`view`→`open`，`copy`→`copy`；解析失败忽略该项）。Body 原始文本。
- JSON 风格（Content-Type 含 `application/json`）：`{title?, message, priority?, tags?, click?, markdown?}`。
- 返回 ntfy 风格 JSON（`time` 为 Unix 秒）。内部复用同一套落库+广播逻辑（抽公共 service 函数，不要复制两份）。

### 2.7 消息接口（契约 §3.5）
- `GET /messages`：默认 `seq DESC`；`before_seq`、`source_id`、`unread=1`、`q`（LIKE，转义 `%`/`_`）；带 `after_seq` 时升序、上限 200、忽略 `before_seq`；`limit` 1–100 默认 30；`has_more` 用多取 1 条判断；`latest_seq` 为全表 MAX(seq)。
- `GET /messages/{id}`、`POST .../read`（幂等，已读不改时间）、`POST .../unread`、`POST /messages/read-all`、`DELETE /messages/{id}`（同时 WS 广播 `message_delete`）。

### 2.8 WebSocket `/api/v1/ws`（`ws-protocol.md`）
- 鉴权：`Authorization` 头优先，兼容 `?token=`。失败 `await ws.close(code=4401)`。来源停用无关。
- `ConnectionManager`：`set` 保存连接；`broadcast(obj)` 逐个 `send_json`，单连接发送超时 10s / 异常 → 移除并关闭；单连接发送队列上限 100（用 `asyncio.Queue` + 每连接 writer task 实现）。
- 连接流程：accept → 校验 → 发 `hello`（`latest_seq`、`ping_interval`）→ 回放（`since_seq` 之后最多 200 条 `message` 帧，升序）→ `sync_complete` → 进入接收循环（`{"type":"ping","t":...}` 回 `pong`；`ack` 忽略；任何帧刷新 `last_seen`）。
- 空闲超时：`3 * ping_interval` 秒内没收到客户端任何帧 → close(1001)。同时服务端每 `ping_interval` 秒发 `{"type":"ping","data":{"t":<ms>}}`（应用层 ping；客户端会忽略或自行回 ping）。**注意**：Starlette 不能直接发协议层 Ping，所以用应用层 `type=ping` 帧代替，这与 `ws-protocol.md` §3 一致。
- `notify` 新建 → `message`；dedup 更新 → `message_update`；删除 → `message_delete`。

### 2.9 清理
- `cleanup_expired(db, retention_days)`：删除 `expires_at IS NOT NULL AND expires_at < now` 或（`retention_days>0` 且 `created_at < now - retention_days`）的消息；返回删除条数。后台任务每小时跑一次；notify 后跑一次。

## 3. 工程约束
- Python 3.11+ 语法；Windows 与 Linux 都能跑；不依赖仅 POSIX 的模块。
- SQLite 单连接 + `asyncio.Lock` 串行写（避免 `database is locked`）；开启 WAL、foreign_keys；`row_factory=aiosqlite.Row`。
- 时间统一 `datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")`（ULID 用毫秒时间戳）。
- 日志用标准 `logging`，**不得打印任何 Token/密码明文**（初始管理员密码除外）。
- 代码整洁：类型标注、必要注释；不写 TODO 占位；所有接口必须真实可用。

## 4. 自检（必须全部执行并把输出摘要写进报告）

在 `<根>\server` 下：
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
```
要求：**全部测试通过**（至少覆盖 §2 每一条：auth、pair、sources、notify 校验/dedup/413/429、html 清洗、ntfy 头/JSON、messages 过滤分页、ws hello/回放/广播/4401、cleanup）。

再手动冒烟（写进报告）：
```powershell
$env:UNOTIFY_DATA_DIR="$env:TEMP\unotify-smoke"; $env:UNOTIFY_ADMIN_PASSWORD="testpass123"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 18080   # 另开一个终端/后台
curl.exe -s http://127.0.0.1:18080/healthz
```
（冒烟完记得关掉进程、删临时数据目录；不要占着端口。）

若 pip 安装失败（网络），改用 `--registry` 不行就 `pip install -i https://pypi.tuna.tsinghua.edu.cn/simple`，并在报告写明用了哪个源。

## 5. 完成报告（写到 `<根>\workbuddy\reports\01-server-core.md`）

```markdown
# 01-server-core 交付报告
- 状态：完成 / 部分完成 / 阻塞
- 改动文件清单：（逐个列出）
- 自检结果：pytest 命令 + 通过/失败数量与关键输出（原样贴摘要）
- 与契约的偏差：（没有写"无"；有则逐条说明）
- 未验证/风险点：（如：未在 Docker 中跑过）
- 给验收人的提示：（例如"限流测试在 conftest 里设为 3 次/分钟"）
```