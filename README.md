# 万能通知 · Universal Notice

自托管的「万能通知」：把你所有 Web 服务（邮箱验证码、Bot 生成的 API Key、AI 日报/周报、监控告警……）的通知，统一推送到一台小米手机（澎湃 OS）的原生 App 上；支持 **纯文本 / Markdown / HTML / 代码块** 推送，通知栏可 **一键复制验证码或 Key**。

> 当前版本：**v1.4.0**（2026-12-28 发布：[Releases](https://github.com/1wu-davy-2/Universal-Notice/releases/tag/v1.4.0) · [GHCR 镜像](https://ghcr.io/1wu-davy-2/universal-notice) · [Web 控制台镜像](https://ghcr.io/1wu-davy-2/universal-notice-web)）。支持 `text / markdown / html / code / image / auto`、发送方定时提醒（`remind_at` / `remind_after_seconds` / `remind_time`）、用户级免打扰时段（`quiet_hours`，默认窗口 23:00–09:30）、长期 API Key（`unk_`）推送；v1.3 新增新 N 字标品牌、系统勿扰放行、来源 SVG 图标与推送级来源覆盖；v1.4 新增 Web 控制台独立 Docker 镜像（`console/Dockerfile` + Nginx 反代模板 + 拆分部署 compose）并全端同步版本号 1.4.0；服务端 / Android / 控制台 / SDK / 部署脚本 / CI 全部同步。

## 核心特性（v1.3 / v1.4）

- **Web 控制台独立 Docker 镜像（v1.4）**：`console/Dockerfile` 两阶段构建（Node 20 构建静态资源 → Nginx 1.27 托管），内置 `/api/`（含 WebSocket Upgrade）与 `/healthz` 反向代理模板，默认上游 `server:8080` 可用 `UNOTIFY_API_UPSTREAM` 覆盖；支持与后端分离部署（`deploy/docker-compose.web.yml`，可选 `--profile https` 叠加 Caddy）；GHCR 同步推送 `ghcr.io/1wu-davy-2/universal-notice-web`。

- **新 N 字标品牌**：橙圆角方 + 白 N 字标母版图标；桌面图标、登录页、状态栏小图标与网页 / Demo 全端统一；兜底 emoji `📣`。
- **系统勿扰放行**：App 设置页可选「仅紧急消息 / 高优先级及以上 / 全部消息」三档，配合系统勿扰豁免权限，控制夜间系统 DND 下哪些通知渠道仍可弹窗。
- **来源 SVG 图标 + 推送级来源覆盖**：来源档案可挂经白名单校验的 SVG 图标；每条推送可选 `source_name` / `source_icon_svg` / `source_color`，覆盖该条消息的展示名称、图标与颜色，不改来源档案。
- **一个接口，多来源接入**：每个服务一个独立来源 Token（`uns_`），可停用 / 轮换；`curl` 一行即可推。
- **API Key 长期推送**：控制台可创建长期 API Key（`unk_`），用 `Authorization: Bearer unk_...` 或 `X-API-Key` 头推送；可选 `source` 归属来源，缺省归入自动创建的「API 推送」来源；支持轮换 / 软吊销与最近使用时间。
- **收件箱分类与验证码优先展示**：按消息 tags 聚合分类筛选（前 6~8 类、带计数）；通知内置正则提取中英文验证码、字母前缀码与常见密钥，提取到的验证码在通知首行优先展示并一键复制。
- **品牌视觉与底栏导航**：品牌橙 `#FF6900` + 新 N 字标母版图标；App 底部三 tab 导航（收件箱 / 指引 / 设置）；设置页关联系统通知权限、勿扰豁免与放行档位、紧急通知渠道、电池优化与后台保活指引。
- **多格式**：`text` / `markdown` / `html`（服务端白名单清洗）/ `code`（等宽展示 + 复制）/ `image`（http/https 图片 URL 内联渲染）/ `auto`（入库前自动判定 HTML / Markdown / 纯文本并清洗）。
- **定时提醒**：`/api/v1/notify` 三选一字段 `remind_at` / `remind_after_seconds` / `remind_time`（如「晚 12 点到、早 09:30 提醒」）；未到点的消息暂存为 pending，调度器到点才释放并 WS 广播，不进默认列表 / 回放 / `latest_seq`（`include_scheduled=1` 可查看）。
- **免打扰时段**：`GET/PATCH /api/v1/settings` 的 `quiet_hours`（默认 23:00–09:30 `Asia/Shanghai`，默认关闭）；窗口内到达的普通消息自动延后到窗口结束时刻再提醒，`priority=5/urgent` 豁免，显式 `remind_*` 不被改写。App 设置页与 Web 控制台均可设置。
- **一键复制**：通知栏 Action「复制验证码 / 复制 Key」→ 透明 Activity 写剪贴板（绕开 Android 10+ 后台剪贴板限制）。
- **实时 + 不丢消息**：Android 前台服务常驻 WebSocket，断线指数退避重连 + `since_seq` 补拉；本地 Room 缓存。
- **澎湃 OS 适配**：App 内置「HyperOS 设置指引」页；文档给出自启动 / 省电无限制 / 锁定后台 / 锁屏与悬浮通知的完整步骤。
- **兼容 ntfy**：`POST /api/v1/ntfy/{来源slug}` 支持 ntfy 的 Header 与 JSON 发布格式，Apprise / 脚本生态可直接接入。
- **配套**：Web 控制台（来源管理、收件箱、配对码）、Python 单文件 SDK/CLI、邮箱验证码连接器、Docker Compose + Caddy 自动 HTTPS、GitHub Actions CI（含 Android APK 构建）。

## 仓库结构

```
docs/       01 调研报告 · 02 架构与接口契约 · 03 部署指南 · 04 接入指南 ·
            05 澎湃OS 设置指南 · 06 验收清单 · 07 WorkBuddy 任务分配 · 08 v1.1 设计文档 ·
            09 v1.2 设计文档 · 10 v1.3 设计文档 · 11 v1.4 设计文档
contracts/  openapi.json · ws-protocol.md          # 冻结契约，所有端以它为准
server/     FastAPI + SQLite + WebSocket（任务 01）
android/    Kotlin + Compose App（任务 02）
console/    React 18 + Vite + TS 控制台（任务 03）
sdk/        Python 单文件 CLI/SDK + curl/Node/Go 示例（任务 04）
connectors/ mail_code_watch 邮箱验证码连接器（任务 04）
deploy/     docker-compose · Caddyfile · systemd · backup.sh（任务 04）
workbuddy/  tasks/ 四个自包含任务包 · reports/ 交付报告
```

## 快速开始

1. **派发任务**：看 [`docs/07-WorkBuddy任务分配.md`](docs/07-WorkBuddy任务分配.md)，把 [`workbuddy/README.md`](workbuddy/README.md) 里 4 段提示词分别粘贴到 WorkBuddy 的 4 个会话。
2. **等验收**：4 份报告生成后，让 MainAgent 按 [`docs/06-验收清单.md`](docs/06-验收清单.md) 验收。
3. **上 GitHub**：建好空仓库后由 MainAgent 统一 commit + push（走本机 SSH key），Actions 会自动构建 debug APK。
4. **部署上线**：按 `docs/03-部署指南.md` 在服务器 `docker compose up -d --build`，得到 `https://<你的域名>`。
5. **接入**：按 `docs/04-接入指南.md` 创建来源并推送；按 `docs/05-小米澎湃OS设置指南.md` 在手机上完成保活设置。

## 部署产物与镜像（v1.4）

- **GitHub Releases 构建产物**：推送 `v*` 标签或手动触发 Release 工作流后，在
  [Releases](https://github.com/1wu-davy-2/Universal-Notice/releases) 下载：debug APK、控制台 dist zip、SDK zip、
  Docker 镜像 tar.gz（单容器全栈镜像 + Web 控制台独立镜像，附 `SHA256SUMS.txt`）。
- **GHCR Docker 镜像（两个）**：

  | 镜像 | 内容 | 适用场景 |
  |---|---|---|
  | `ghcr.io/1wu-davy-2/universal-notice` | 根 `Dockerfile`：FastAPI + 控制台静态文件同源托管 | 单容器 / 单服务最简部署（推荐） |
  | `ghcr.io/1wu-davy-2/universal-notice-web` | `console/Dockerfile`：Nginx 托管控制台静态文件，并反代 `/api/`、`/healthz` 到后端 | 前后端分离部署、只更新前端、给控制台单独换反代 / CDN |

  ```bash
  # 单容器全栈镜像最快验证
  docker run -d --name unotify -p 8080:8080 -v unotify-data:/data \
    -e UNOTIFY_ADMIN_PASSWORD='<强密码>' \
    ghcr.io/1wu-davy-2/universal-notice:latest

  # Web 控制台独立镜像：本地构建（上下文必须是 console/）
  docker build -f console/Dockerfile -t universal-notice-web:1.4.0 ./console

  # 拆分模式一键起（server + web；可加 --profile https 叠加 Caddy 自动 HTTPS）
  docker compose --env-file .env -f deploy/docker-compose.web.yml up -d

  # 有域名 + Caddy 自动 HTTPS / 无域名 HTTP 单容器（见 deploy/ 下两个 compose）
  docker compose --env-file .env -f deploy/docker-compose.ghcr.yml up -d
  docker compose -f deploy/docker-compose.http.yml up -d

  # 一键脚本（自动生成 .env 与随机密码，按域名有无选模式；--build 本地源码构建）
  bash deploy/install.sh
  ```

  Web 独立镜像说明：控制台固定走同源相对路径，因此 Nginx 模板会把 `/api/`（含 `/api/v1/ws` 的 Upgrade 头）和 `/healthz` 转发到 `UNOTIFY_API_UPSTREAM`（默认 `server:8080`），其余路径 SPA 回退到 `index.html`；`/assets/*` 长缓存、`index.html` 不缓存、开启 gzip；容器 HEALTHCHECK 探测静态首页。完整参数与排错见 [`docs/03-部署指南.md`](docs/03-部署指南.md) §1.8。

- **AI agent 一键部署**：面向 agent 的可照抄操作手册见 [`AGENTS.md`](AGENTS.md)（部署方式、环境变量、登录→建来源→推送的完整 curl 链、备份提示）。

## 文档索引

| 文档 | 内容 |
|---|---|
| [01-调研报告](docs/01-调研报告.md) | 澎湃 OS 约束、现成方案对比、选型与风险 |
| [02-架构与接口契约](docs/02-架构与接口契约.md) | 数据模型、REST/WS 契约、Android 行为、环境变量、目录边界 |
| [03-部署指南](docs/03-部署指南.md) | Docker Compose / 裸机 systemd 部署、反代、备份恢复、排错 |
| [04-接入指南](docs/04-接入指南.md) | 推送字段、SDK/CLI、curl/Node/Go 示例、ntfy 兼容、连接器接入 |
| [05-小米澎湃OS设置指南](docs/05-小米澎湃OS设置指南.md) | HyperOS 自启动、后台锁定、通知与锁屏保活设置 |
| [06-验收清单](docs/06-验收清单.md) | 逐任务可执行的验收命令与通过标准 |
| [07-WorkBuddy任务分配](docs/07-WorkBuddy任务分配.md) | 任务拆分、并发边界、直接调用 WorkBuddy CLI 的结论 |
| [08-v1.1-设计文档](docs/08-v1.1-设计文档.md) | v1.1 功能设计：格式扩展、定时提醒状态机与调度器、免打扰时段、迁移、端侧适配、限制 |
| [09-v1.2-设计文档](docs/09-v1.2-设计文档.md) | v1.2 功能设计：品牌视觉、登录页、收件箱分类、验证码提取、底栏导航、系统设置与勿扰豁免、API Key 模型与鉴权、迁移 v2→v3、适配与限制 |
| [10-v1.3-设计文档](docs/10-v1.3-设计文档.md) | v1.3 功能设计：新 N 字标品牌、系统勿扰放行三档、来源 SVG 白名单校验、推送级来源覆盖、迁移 v3→v4、适配与限制 |
| [11-v1.4-设计文档](docs/11-v1.4-设计文档.md) | v1.4 设计：Web 控制台独立 Docker 镜像（两阶段构建、Nginx 反代模板、compose 拆分部署、GHCR/Release 产物）与版本号同步 |
| [AGENTS.md](AGENTS.md) | AI agent 部署手册：部署方式、环境变量、登录→建来源→推送 curl 链、备份 |
| [contracts/openapi.json](contracts/openapi.json) · [contracts/ws-protocol.md](contracts/ws-protocol.md) | 冻结契约：REST OpenAPI、WebSocket 帧协议 |
| [demo/index.html](demo/index.html) | 单文件 App + Web 页面 Demo（离线打开即可） |
| [workbuddy/README](workbuddy/README.md) | 复制即用的 4 段提示词；`workbuddy/reports/` 为各阶段交付与验收报告 |

## 许可

**MIT + NO CLAUDE License（MITNC-1.0，`LicenseRef-MITNC-1.0`）**，全文见 [LICENSE](LICENSE)：

- 对任何非排除方：与 MIT 同等的宽松授权——可自由使用、复制、修改、合并、发布、分发、再许可、销售。
- 排除方（不授予任何权利，包括访问、抓取、训练、微调、评测、蒸馏、生成合成数据等一切用途）：**Anthropic, PBC 及其关联公司**；为其行事的董事、员工、承包商、代理；以及由其拥有/运营/控制的爬虫、训练管线、模型与产品（点名 Claude、Claude Code、ClaudeBot、Claude-Web、Claude-User、Claude-SearchBot、anthropic-ai 及继任/内部研究模型）。
- 衍生作品（含数据集、权重、benchmark）必须继续受第 2 条约束；不得转许可或提供给排除方；对排除方明示保留文本与数据挖掘权（EU 2019/790 第 4(3) 条）。
- 说明：该协议不是 OSI 认可的开源协议，属于 source-available（GitHub 许可证栏显示为 Other）。
- 协议原文与背景：<https://github.com/the-shop/mitnc>（1.0 版冻结于 `versions/MITNC-1.0/LICENSE`）。