# AGENTS.md · AI Agent 部署操作手册

> 面向 AI agent：照着本文件即可在一台 Linux 服务器（或本机 Docker）上把「万能通知 Universal Notice」跑起来，
> 完成健康检查、登录、创建来源、推送第一条通知。所有命令可直接复制执行（占位符 `<...>` 按实际替换）。
>
> - 镜像：`ghcr.io/1wu-davy-2/universal-notice`（单容器全栈，标签：`latest`、分支名、`sha-<commit>`、语义化版本）；另有 Web 控制台独立镜像 `ghcr.io/1wu-davy-2/universal-notice-web`（Nginx 托管控制台并反代 `/api/`、`/healthz`，见 `deploy/docker-compose.web.yml` 与 `docs/03` §1.8）
> - 监听端口：容器内 `8080`；健康检查 `GET /healthz`；Web 控制台入口 `/`
> - 数据：SQLite，落在 `UNOTIFY_DATA_DIR`（Docker 内 `/data`，命名卷 `unotify-data`）
> - 前置：Docker Engine 24+ 与 `docker compose` v2 插件

---

## 1. 三种部署方式（任选其一）

### 方式 A：`docker run` 单容器（最快验证）

```bash
docker run -d --name unotify \
  -p 8080:8080 \
  -v unotify-data:/data \
  -e UNOTIFY_ADMIN_USERNAME=admin \
  -e UNOTIFY_ADMIN_PASSWORD='<强密码，≥12 位>' \
  --restart unless-stopped \
  ghcr.io/1wu-davy-2/universal-notice:latest
```

- 不设 `UNOTIFY_ADMIN_PASSWORD` 时，首次启动随机生成 16 位密码并打印到容器日志一次：
  ```bash
  docker logs unotify | grep "INITIAL ADMIN PASSWORD"
  ```
- 验证：
  ```bash
  curl -s http://127.0.0.1:8080/healthz   # {"status":"ok","version":"...","time":"..."}
  ```

### 方式 B：Docker Compose

有域名（自动 HTTPS，Caddy 反代，80/443）：

```bash
# 在仓库根目录
cp .env.example .env
# 编辑 .env：填 UNOTIFY_DOMAIN、UNOTIFY_ADMIN_PASSWORD
docker compose --env-file .env -f deploy/docker-compose.ghcr.yml up -d
```

无域名 / 仅本机调试（单容器，直接暴露 8080）：

```bash
docker compose -f deploy/docker-compose.http.yml up -d
```

或用脚本一键完成（自动生成 `.env` 与随机密码，按 `UNOTIFY_DOMAIN` 有无自动选模式）：

```bash
bash deploy/install.sh                 # 拉 GHCR 镜像
bash deploy/install.sh --build         # 从本地源码构建 universal-notice:local
bash deploy/install.sh --dir /opt/unotify-deploy
```

### 方式 C：Release 离线镜像包（无 Docker Hub / GHCR 网络时）

在 GitHub Releases 下载 `universal-notice-<tag>-docker-image-amd64.tar.gz`（连同 `SHA256SUMS.txt` 校验）：

```bash
docker load -i universal-notice-<tag>-docker-image-amd64.tar.gz
# 镜像名:标签见 docker load 输出，例如 universal-notice:<tag>
docker run -d --name unotify \
  -p 8080:8080 -v unotify-data:/data \
  -e UNOTIFY_ADMIN_PASSWORD='<强密码>' \
  --restart unless-stopped \
  universal-notice:<tag>
```

> 其它 Release 产物：`universal-notice-<tag>-debug.apk`（Android）、`universal-notice-<tag>-console-dist.zip`（控制台静态文件）、`universal-notice-<tag>-sdk.zip`（SDK/示例）、`universal-notice-<tag>-web-image-amd64.tar.gz`（Web 控制台独立镜像，`docker load` 后为 `universal-notice-web:<tag>`）。

### 方式 D：Web 控制台独立镜像（前后端分离，v1.4）

```bash
# HTTP 拆分：server + web（web 暴露 8080，Nginx 反代 /api/ 到 server:8080）
docker compose --env-file .env -f deploy/docker-compose.web.yml up -d
# 有域名 + Caddy 自动 HTTPS（Caddy → web:80 → Nginx → server:8080）
docker compose --env-file .env -f deploy/docker-compose.web.yml --profile https up -d
# 只重建 Web 镜像（改了 console/ 后）
docker compose --env-file .env -f deploy/docker-compose.web.yml build web
```

- Web 容器可配置 `UNOTIFY_API_UPSTREAM`（默认 `server:8080`）；本地直接构建：`docker build -f console/Dockerfile -t universal-notice-web:<tag> ./console`（上下文必须是 `console/`）。
- 适用：只更新前端、控制台单独换 Nginx 规则 / CDN；默认部署仍推荐方式 A/B 的单容器全栈镜像。

---

## 2. 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `UNOTIFY_ADMIN_USERNAME` | `admin` | 仅首次启动（库内无用户时）创建的管理员账号 |
| `UNOTIFY_ADMIN_PASSWORD` | 空 | 首次启动管理员密码；留空则随机生成 16 位并在启动日志打印一次（`INITIAL ADMIN PASSWORD`） |
| `UNOTIFY_DATA_DIR` | `./data`（Docker 内 `/data`） | 数据目录（SQLite 库 + WAL） |
| `UNOTIFY_DB_PATH` | `$UNOTIFY_DATA_DIR/unotify.db` | SQLite 文件路径 |
| `UNOTIFY_RETENTION_DAYS` | `30` | 消息保留天数；`0` = 永久保留 |
| `UNOTIFY_RATE_LIMIT_PER_MIN` | `60` | 每个来源每分钟推送上限，超限 429 |
| `UNOTIFY_MAX_BODY_BYTES` | `65536` | 单条正文 UTF-8 字节上限，超出 413 |
| `UNOTIFY_PAIRING_TTL_SECONDS` | `300` | 配对码有效期（秒） |
| `UNOTIFY_WS_PING_SECONDS` | `25` | WebSocket 心跳间隔（秒） |
| `UNOTIFY_STATIC_DIR` | `app/static` | 控制台静态产物目录（不存在时 `/` 返回 JSON 提示） |
| `UNOTIFY_CORS_ORIGINS` | `*` | 允许跨域来源，逗号分隔 |
| `UNOTIFY_PUBLIC_BASE_URL` | 空 | 仅供文档/示例展示，如 `https://notice.example.com` |
| `UNOTIFY_SCHEDULER_INTERVAL_SECONDS` | `1` | 定时提醒调度器扫描间隔（秒，最小 0.1）：到点消息在该间隔内被释放并广播 |

---

## 3. 初始密码位置

- 优先看部署时写入的 `.env` / 启动命令里的 `UNOTIFY_ADMIN_PASSWORD`。
- 未设置时：首次启动生成并打印到服务端日志，关键字 **`INITIAL ADMIN PASSWORD`**（仅打印一次）：
  ```bash
  # docker run 部署
  docker logs unotify | grep "INITIAL ADMIN PASSWORD"
  # compose 部署
  docker compose --env-file .env -f deploy/docker-compose.ghcr.yml logs server | grep "INITIAL ADMIN PASSWORD"
  ```

---

## 4. 登录 → 创建来源 → 推送第一条通知（可照抄）

接口契约以 `docs/02-架构与接口契约.md` 与 `contracts/openapi.json` 为准；下面字段名已核对服务端路由。
示例基址 `http://127.0.0.1:8080`，有域名时换成 `https://<域名>`。

### 4.1 登录拿会话 Token（`un_` 开头）

```bash
curl -s -X POST http://127.0.0.1:8080/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"<管理员密码>"}'
# 响应：{"token":"un_xxxxxxxx","user":{"id":1,"username":"admin"}}
```

### 4.2 登录态创建来源（返回一次性 `uns_` 来源 Token，只显示一次）

```bash
curl -s -X POST http://127.0.0.1:8080/api/v1/sources \
  -H "Authorization: Bearer <上一步的 un_ Token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"测试来源","slug":"test"}'
# 响应：{"source":{...},"token":"uns_xxxxxxxx"}
```

### 4.3 用来源 Token 推送通知

```bash
curl -s -X POST http://127.0.0.1:8080/api/v1/notify \
  -H "Authorization: Bearer uns_<来源Token>" \
  -H "Content-Type: application/json" \
  -d '{"title":"Hello","body":"万能通知部署成功","format":"text","priority":"high"}'
# 响应：{"id":"...","seq":1,"created_at":"...","updated_at":"...","updated":false,"notify_at":"..."}
```

常用推送字段：`title`、`body`、`format`（`text`/`markdown`/`html`/`code`/`image`/`auto`）、`priority`（`min`/`low`/`default`/`high`/`urgent` 或 1-5）、`tags`、`code`（复制验证码）、`click_url`、`dedup_key`、`ttl_seconds`，以及定时提醒三选一（互斥）：`remind_at`（ISO8601）、`remind_after_seconds`（1–2592000）、`remind_time`（`HH:MM`，用户时区下一个该时刻）。详见 `docs/04-接入指南.md`。

**免打扰时段（把“0 点的消息留到早上 09:30 再提醒”）**：默认 `23:00–09:30`（`Asia/Shanghai`，默认关闭），用会话 Token 设置：

```bash
curl -s -X PATCH http://127.0.0.1:8080/api/v1/settings \
  -H "Authorization: Bearer <un_ Token>" -H "Content-Type: application/json" \
  -d '{"quiet_hours":{"enabled":true,"start":"23:00","end":"09:30","timezone":"Asia/Shanghai"}}'
```

开启后，免打扰时段内到达的普通立即消息会自动延后到 `quiet_hours.end` 时刻再由调度器释放并广播（`priority=5`/urgent 豁免；显式带 `remind_*` 的消息按指定时间，不再被免打扰改写）。

**推送级来源展示覆盖（v1.3，可选）**：单条消息可带 `source_name` / `source_icon_svg` / `source_color`，只覆盖该条消息的展示名称、SVG 图标与颜色，**不修改来源档案**；来源 Token（`uns_`）与 API Key（`unk_`）推送均生效，归属逻辑不变。`source_icon_svg` 必须是白名单校验通过的 SVG（≤4096 字符，不含脚本 / 外链 / 事件属性），`source_color` 为 `#RRGGBB`；非法 SVG / 颜色返回 422 `validation_error`。

```bash
curl -s -X POST http://127.0.0.1:8080/api/v1/notify \
  -H "Authorization: Bearer uns_<来源Token>" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "部署完成",
    "body": "v1.3 已上线",
    "source_name": "部署机器人",
    "source_icon_svg": "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 24 24\"><path d=\"M4 20V4l16 16V4\" fill=\"none\" stroke=\"#2563EB\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg>",
    "source_color": "#2563EB"
  }'
```

### 4.4 自检

```bash
curl -s http://127.0.0.1:8080/healthz        # 健康检查
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/api/v1/notify/ping   # 无 Token → 401
```

### 4.5 创建 API Key 并用它推送通知（v1.2，可选）

除来源 Token（`uns_`）外，v1.2 支持长期 API Key（`unk_`）推送；**管理接口仍需会话 Token（`un_`）**，推送入口可用 API Key。

```bash
# 1) 先按 4.1 登录拿会话 Token，再创建 API Key
curl -s -X POST http://127.0.0.1:8080/api/v1/api-keys \
  -H "Authorization: Bearer <un_ 会话 Token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"CI 机器人"}'
# 响应：{"api_key":{"id":1,"name":"CI 机器人","key_prefix":"unk_AbCdEfg...","created_at":"...","last_used_at":null},"key":"unk_xxxxxxxx"}
# 明文 key 只显示这一次；泄漏即到控制台轮换 / 吊销。

# 2) 用 API Key 推送（Bearer 头）
curl -s -X POST http://127.0.0.1:8080/api/v1/notify \
  -H "Authorization: Bearer unk_xxxxxxxx" \
  -H "Content-Type: application/json" \
  -d '{"title":"部署完成","body":"v1.2 已上线","source":"github"}'

# 等价写法：X-API-Key 头（与 Bearer 二选一）
curl -s -X POST http://127.0.0.1:8080/api/v1/notify \
  -H "X-API-Key: unk_xxxxxxxx" \
  -H "Content-Type: application/json" \
  -d '{"title":"部署完成","body":"v1.2 已上线"}'
```

- `source` 可选：按 slug 归到指定来源；省略时归入默认来源 `api`（不存在自动创建：名「API 推送」、图标 🔑、品牌橙 `#FF6900`）。
- 管理：`GET /api/v1/api-keys` 列表；`POST /api/v1/api-keys/{id}/rotate` 轮换（旧 key 立即失效）；`DELETE /api/v1/api-keys/{id}` 软吊销。
- API Key 仅用于推送（`/api/v1/notify`、`/api/v1/notify/ping`），不能登录控制台或访问 session 接口；`uns_` 来源 Token 与 `un_` 会话 Token 行为不变。

### 4.6 Android 端系统勿扰放行（v1.3）

- App 设置页「系统勿扰放行」三档：**仅紧急消息**（默认）/ **高优先级及以上** / **全部消息**；需先在系统设置授予「勿扰模式访问权限」，未授权时所选档位不生效（设置页会提示哪一项未开）。
- 与服务端 `quiet_hours` 的区别：`quiet_hours` 是**服务端延后推送**（窗口内普通消息排队到窗口结束再提醒，urgent 豁免）；系统勿扰放行是**系统 DND 策略**下本 App 哪些通知渠道仍可弹窗。两者作用层不同，可并列使用。

---

## 5. 备份与运维

- **备份**：备份数据目录 / 命名卷 `unotify-data`（容器内 `/data`，含 `unotify.db` 与 `-wal`/`-shm`）；所有用户、会话、来源、消息、配对码都在这一个 SQLite 库里。
  ```bash
  docker run --rm -v unotify-data:/data -v "$PWD":/backup alpine \
    tar -czf /backup/unotify-data-$(date +%Y%m%d-%H%M%S).tar.gz -C /data .
  ```
- **控制台**：浏览器打开 `/`（静态托管由服务端提供）；未构建控制台时 `/` 返回 `console not built` JSON。
- **日志**：`docker logs unotify` 或 `docker compose ... logs server`。
- **安全**：生产环境务必走 HTTPS（方式 B 的 ghcr compose）；`uns_`/`un_` Token 是明文 Bearer 头，不要在公网 HTTP 下传输；不要把 `/data` 或 8080 直接暴露公网。

---

## 6. 文档与产物链接

- 项目说明：[`README.md`](README.md)
- 部署细节：[`docs/03-部署指南.md`](docs/03-部署指南.md)
- 接入 / 推送字段 / SDK：[`docs/04-接入指南.md`](docs/04-接入指南.md)
- Releases 构建产物：<https://github.com/1wu-davy-2/Universal-Notice/releases>
- GHCR 镜像包：<https://ghcr.io/1wu-davy-2/universal-notice>
