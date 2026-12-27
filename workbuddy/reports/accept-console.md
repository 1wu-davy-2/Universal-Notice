# 03 · Web 控制台交付验收报告（accept-console）

- **验收结论：通过**（`npm ci` / `typecheck` / `build` 零错误；真实后端联调 58 项功能用例全部通过；未发现需要修改 `console/` 源码的缺陷，修复清单为空）。
- 验收范围：`console/`（React 18 + Vite 5 + TypeScript），对照 `docs/06-验收清单.md` §3、`docs/02-架构与接口契约.md` §6 及 §1/§3、`workbuddy/reports/03-web-console.md`、`console/src` 全部源码与 `console/package.json`、`vite.config.ts`。
- 执行环境：Windows 本机，PowerShell 7（未用 Bash）；Node `v22.23.4`（`C:\Users\ww\.workbuddy\binaries\node\versions\22.23.4-6`）、npm `10.9.9`；服务端解释器 `server/.venv/Scripts/python.exe`。
- 边界：仅写 `console/` 与本报告；未修改 `server/`、`sdk/`、`demo/`、`e2e/`、`android/`、`deploy/`、`contracts/`、`docs/`、`workbuddy/tasks/`；未执行 `git add/commit/push`。联调用临时数据目录位于 `%TEMP%`，未污染仓库 `./data`；收尾已停止后端进程并清理临时目录。

---

## 1. 构建结果

| 步骤 | 命令（`console/` 目录，PATH 前置 Node 22） | 结果 | 备注 |
|---|---|---|---|
| 依赖安装 | `npm ci --no-audit --no-fund` | ✅ `added 167 packages in 13s` | `package-lock.json` 存在（lockfileVersion 3）；`npm ci` 干净重装成功 |
| 类型检查 | `npm run typecheck`（`tsc --noEmit`） | ✅ exit 0，无任何报错输出 | strict + `noUnusedLocals/noUnusedParameters/noFallthroughCasesInSwitch` |
| 生产构建 | `npm run build`（`tsc --noEmit && vite build`） | ✅ exit 0，`✓ 295 modules transformed`，`built in 1.98s` | 产物见下 |
| 产物核对 | `console/dist/index.html`、`console/dist/assets/*` | ✅ 生成 | 资源引用为根路径绝对路径 `/assets/index-*.js`、`/assets/index-*.css`；SPA history 路由 |

构建产物摘要：

```
dist/index.html                   0.90 kB │ gzip:   0.60 kB
dist/assets/index-CkRl7RYs.css   19.78 kB │ gzip:   4.71 kB
dist/assets/index-ClTxfnDz.js   377.09 kB │ gzip: 119.18 kB
```

- `index.html`：`lang="zh-CN"`、`<title>万能通知 · 控制台</title>`、内联 SVG favicon、`<meta name="color-scheme" content="light dark">`。
- 后端静态托管复核：`UNOTIFY_STATIC_DIR` 指向 `console/dist` 后，`GET /`、`/login`、`/sources`、`/settings` 及任意非 API 深链均返回 `200` + `index.html`（SPA fallback 正常，刷新不丢路由）。

## 2. 联调环境（真实后端）

- 启动方式：`server/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir . --host 127.0.0.1 --port 18082`（工作目录 `server/`）。
- 环境变量：
  - `UNOTIFY_DATA_DIR=%TEMP%\unotify-accept-02`（独立临时目录，未用仓库 `./data`）
  - `UNOTIFY_ADMIN_USERNAME=admin`
  - `UNOTIFY_ADMIN_PASSWORD=acceptpass123`
  - `UNOTIFY_RATE_LIMIT_PER_MIN=300`
  - `UNOTIFY_STATIC_DIR=<仓库>\console\dist`（控制台由后端同源静态托管）
- 健康检查：轮询 `GET /healthz` → `200`，`{"status":"ok","version":"1.0.0",...}`。
- 联调方案选择：`vite.config.ts` 的 dev 代理目标写死 `http://127.0.0.1:8080`，**不支持环境变量覆盖端口**；本次未走 `npm run dev` 代理，改为「`npm run build` 产物由后端 `UNOTIFY_STATIC_DIR` 同源托管」，浏览器直接访问 `http://127.0.0.1:18082/`。接口基址前端为空串（`API_BASE=''`），同源部署不依赖 CORS/代理。
- 浏览器自动化：Playwright Core 1.66.1 驱动本机已预装 Chromium（`ms-playwright/chromium-1234`），headless；脚本位于 `%TEMP%\unotify-acctest\`（仓库外，不入库）。全程 `pageerror` 为空。

## 3. 逐项检查表

> 结果列：✅ 通过；⚠️ 通过但有备注。测试编号与脚本输出对应。

### 3.1 登录与会话（A 组）

| # | 验收项 | 操作 / 命令 | 结果 | 备注 |
|---|---|---|---|---|
| A01 | 未登录访问 `/` 跳 `/login` | 打开 `http://127.0.0.1:18082/` | ✅ | 自动重定向 `/login`，标题「万能通知 · 控制台」 |
| A02 | 错误密码提示 | 输入 `admin` / 错误密码 → 提交 | ✅ | 横幅「用户名或密码错误」；服务端返回 401 `unauthorized` |
| A03 | 正确登录进入收件箱并写入 Token | 输入 `admin` / `acceptpass123` → 提交 | ✅ | 进入 `/`；`localStorage["unotify_token"]` 写入，前缀 `un_` |
| A04 | 刷新保持登录 | 登录后 `reload` 页面 | ✅ | 仍停留在 `/`，Token 保留，未回登录页 |

### 3.2 收件箱（B 组）

| # | 验收项 | 操作 / 命令 | 结果 | 备注 |
|---|---|---|---|---|
| B01 | 多类型消息列表渲染 | 经来源 Token 推送 5 条：text(low)、markdown(high，code+复制动作+tags)、html(urgent，tags)、code(default，复制动作)、markdown(min，open 动作+tags) | ✅ | 列表 5 条，覆盖全部 5 档优先级（min=1/low=2/default=3/high=4/urgent=5） |
| B02 | 搜索命中 | 搜索框输入 `GitHub` → 提交 | ✅ | 命中 1 条 |
| B03 | 无结果搜索 | 输入不存在关键词 `不存在的关键词 xyz` | ✅ | 列表 0 条空态 |
| B04 | 详情打开 | 点击「GitHub 验证码」 | ✅ | 详情标题、来源、时间、格式/优先级 chips、tags、动作按钮齐全 |
| B05 | Markdown 渲染 | 详情正文 | ✅ | 粗体 `<strong>` 渲染；表格 GFM、围栏代码、链接均正常（见 G03） |
| B06 | 验证码复制动作 | 详情动作区 | ✅ | 「复制验证码」按钮（服务端为 `code` 自动追加 copy 动作） |
| B07 | 选中自动标已读 | 点开未读消息 | ✅ | 读态显示「已读于 …」；列表未读蓝点消失 |
| B08 | 仅未读筛选 | 勾选「仅未读」 | ✅ | 剩 4 条（已读 1 条被过滤） |
| B09 | 标为未读 | 详情点「标为未读」 | ✅ | 读态回到「未读」，蓝点恢复 |
| B10 | 来源筛选下拉 | 来源下拉选项 | ✅ | 含「全部来源」+ 🧪 验收来源 |
| B11 | HTML 沙箱隔离 | 打开「HTML 安全测试」 | ✅ | `<iframe class="html-preview-frame" sandbox="" srcDoc=...>`；`sandbox` 为空字符串，**不含 `allow-scripts` / `allow-same-origin`** |
| B12 | HTML 注入不执行 | 同上详情 | ✅ | `window.__injected` 为 `undefined`；无脚本弹窗（dialog 数 0）；服务端 nh3 已在入库前剥离 `<script>`/`onclick`/`onerror`，存库 body 为 `<p>点击我 <b>加粗</b></p>` |
| B13 | 删除消息 | 删除「部署完成通知」 | ✅ | 确认后列表 4 条，自动切到下一条 |

### 3.3 来源管理（C 组）

| # | 验收项 | 操作 / 命令 | 结果 | 备注 |
|---|---|---|---|---|
| C01 | 来源列表初始加载 | 进入 `/sources` | ✅ | 初始 1 行（验收来源） |
| C02 | 新建来源弹窗一次性明文 Token | 填名称「API 监控」、slug `api-mon`、图标 🤖 → 创建 | ✅ | 弹窗展示 `uns_` 开头明文 Token（长度 47），可一键复制；警告「只显示这一次」 |
| C03 | 关闭后仅显示前缀 | 关闭弹窗回列表 | ✅ | 行内仅 `uns_xxxx…` 前缀，不含明文 Token |
| C04 | 明文 Token 推送成功 | 页面上下文 fetch `POST /api/v1/notify`（Bearer 明文 Token） | ✅ | `201`，消息落库 |
| C05 | 非法 slug 前端校验 | slug 填 `Bad Slug!` → 提交 | ✅ | 前端报错「slug 只能包含小写字母、数字和连字符，须以字母或数字开头，最长 32 位」，未发请求 |
| C06 | 重复 slug 服务端报错 | 再建一个 slug `api-mon` | ✅ | 服务端 `409 validation_error`，文案「slug already exists」在表单横幅展示 |
| C07 | 停用后推送 403 | 点「停用」→ 同 Token 推送 | ✅ | `403 forbidden` |
| C08 | 启用后恢复 | 点「启用」→ 同 Token 推送 | ✅ | `201` |
| C09 | 轮换弹窗新 Token | 点「轮换 Token」→ 确认 | ✅ | 弹窗展示新 `uns_` 明文 Token |
| C10 | 旧 Token 失效 | 旧 Token 推送 | ✅ | `401 unauthorized` |
| C11 | 新 Token 可用 | 新 Token 推送 | ✅ | `201` |
| C12 | 删除来源 | 点「删除」→ 确认 | ✅ | 行移除，列表回到 1 行 |
| C13 | 级联删除消息 | 删除后 `GET /api/v1/messages` 核对 | ✅ | 该来源消息全部消失（剩余 0 条属于已删来源） |

### 3.4 设置页（D 组）

| # | 验收项 | 操作 / 命令 | 结果 | 备注 |
|---|---|---|---|---|
| D01 | 账号信息展示 | 进入 `/settings` | ✅ | 用户名 `admin`、用户 ID `1`、服务端版本 `1.0.0`、WS 路径 `/api/v1/ws` |
| D01b | curl 接入示例与契约一致 | 设置页「接入说明」curl 代码块 | ✅ | `curl -X POST '<origin>/api/v1/notify' -H 'Authorization: Bearer uns_你的Token' -H 'Content-Type: application/json' -d '{...}'`，含 title/body/format/priority/code，附复制按钮；与 docs/02 §3.6 示例口径一致 |
| D02 | 生成 6 位配对码 | 点「生成配对码」 | ✅ | 大号 6 位数字（如 `246 946`），剩余 `05:00` |
| D03 | 倒计时递减 | 间隔约 1.2s 复核 | ✅ | `05:00 → 04:59`，倒计时在走 |
| D04 | 配对码换会话 Token | `POST /api/v1/auth/pair` `{code, device_name:"playwright-test"}` | ✅ | `200`，返回 `un_` 会话 Token，与登录同权 |
| D05 | 旧密码错误报错 | 旧密码填错误值、新密码 `acceptpass456` → 提交 | ✅ | `422 validation_error`，文案「old password is incorrect」；**未被登出**（401 仅用于会话失效，旧密码错走 422） |
| D06 | 新密码不足 8 位 | 新密码填 `short` | ✅ | 前端拦截「新密码至少 8 位」，未发请求 |
| D07 | 修改密码成功 | 旧 `acceptpass123` / 新 `acceptpass456`（两次一致）→ 提交 | ✅ | 横幅「已修改，其它设备需重新登录」；当前会话保留 |
| D08 | 旧密码登录失败 | `POST /auth/login` 用旧密码 | ✅ | `401` |
| D09 | 新密码登录成功 | 用新密码登录 | ✅ | `200`，返回 Token |
| D10 | 退出登录清 Token | 点「退出登录」 | ✅ | Token 清除，回到 `/login` |

### 3.5 401 处理（E 组）

| # | 验收项 | 操作 / 命令 | 结果 | 备注 |
|---|---|---|---|---|
| E01 | 篡改 Token 调接口跳回登录 | 登录后把 `localStorage["unotify_token"]` 改为乱码，访问 `/settings` | ✅ | `/auth/me` 返回 401 → 前端清 Token 并 `location.replace('/login')`，落地 `/login`，Token 已清空 |

### 3.6 渲染 / 响应式 / 深色 / 分页（F、G、M、P 组）

| # | 验收项 | 操作 / 命令 | 结果 | 备注 |
|---|---|---|---|---|
| F01 | 390px 宽度无横向溢出 | 视口 390×844 打开收件箱 | ✅ | `scrollWidth - clientWidth = 0px` |
| F02 | 深色模式生效 | 模拟 `prefers-color-scheme: dark` 重载 | ✅ | 正文背景 `rgb(15, 17, 21)`（深色变量集生效） |
| F03 | 无 JS 运行时错误 | 全程监听 `pageerror` | ✅ | `pageerrors=[]`；浏览器控制台出现的 7 条 4xx 资源日志均为**有意触发的负向用例**（A02/C06/C07/C10/D05/D08/E01），非未预期错误 |
| G01 | code 消息等宽块 | 打开「API Key 样例」 | ✅ | `.code-block code` 展示 `sk-live-…` 等宽内容 |
| G02 | markdown open 动作链接 | 打开「发布清单 v1.2.0」 | ✅ | open 动作 `href=https://example.com/CHANGELOG`，`target=_blank rel=noopener noreferrer` |
| G03 | Markdown 表格 | 同上详情 | ✅ | GFM 表格 `<table>` 渲染 1 个 |
| G04 | tags 渲染 | 同上 | ✅ | `#release`、`#changelog` 标签展示 |
| G05 | 全程无 pageerror | — | ✅ | 无 JS 异常 |
| M01 | 窄屏默认列表 | 390px 视图 | ✅ | 列表可见 |
| M02 | 点选后整屏详情 | 点击首条消息 | ✅ | 详情可见、列表隐藏（`has-selection` 切换） |
| M03 | 返回列表 | 点「← 返回列表」 | ✅ | 回到列表视图 |
| P01 | 首屏分页 30 条 | 压测推送 35 条后进入收件箱 | ✅ | 首屏 30 条 |
| P02 | 加载更多按钮出现 | 首屏后 | ✅ | `.load-more` 可见 |
| P03 | 加载更多翻页 | 点「加载更多」 | ✅ | 合计 39 条（4 条历史 + 35 条压测） |
| P04 | 无更多后按钮隐藏 | 翻页后 | ✅ | 加载更多按钮隐藏 |
| P05 | 翻页无 pageerror | — | ✅ | 无 JS 异常 |

## 4. 修复清单

| 文件 | 问题 | 改动 |
|---|---|---|
| — | 联调未发现需要修改 `console/src` 或 `console/` 配置的缺陷 | 无改动 |

> 说明：58 项功能用例（A/B/C/D/E/F/G/M/P 组）实测通过；类型检查与生产构建零错误；全程无 `pageerror`。前序报告 03 已修复的「标为未读 `busyAction` 未复位」问题本次复测正常（B09 通过）。

## 5. 跨范围发现（未改动，仅记录）

1. **服务端行为与契约一致，未发现跨端缺陷**：
   - 登录失败 `401 unauthorized`；重复 slug `409 validation_error`；停用来源推送 `403 forbidden`；轮换后旧 Token `401 unauthorized`；旧密码错误 `422 validation_error`（非 401，不会误登出控制台）；配对码无效 `400 pairing_invalid`、过期 `410 pairing_expired`。
   - `GET /api/v1/sources` 列表响应不含明文 `token` 字段（仅 `token_prefix`）；明文 Token 仅创建/轮换时返回一次。
   - HTML 入库前由服务端 nh3 白名单清洗：剥离 `<script>`、`on*` 事件属性、`style`，保留 `<b>/<strong>/<a>` 等白名单标签与安全属性；控制台侧不再重复做 HTML 净化，以 iframe 空 sandbox 做二次隔离。
2. **控制台未捆绑 DOMPurify**（契约 §6 依赖清单列出 `dompurify@3`，任务包 03 明确「HTML 用 iframe sandbox 渲染，不需要 DOMPurify」）：实际未引入该依赖，HTML 渲染为 `<iframe sandbox="" srcDoc>`；与前序报告 03 记录的偏差一致，本次复测安全边界有效。
3. **dev 代理端口写死**：`vite.config.ts` 代理目标硬编码 `http://127.0.0.1:8080`，未读取环境变量；本次联调以静态托管绕过。若后续 `npm run dev` 需对接非 8080 本地端口，需手动改配置或为代理目标加环境变量（属可选增强，不在本次验收红线内）。
4. **未触碰其它范围**：本次未修改 `server/ sdk/ connectors/ deploy/ demo/ e2e/ android/ contracts/ docs/ workbuddy/tasks/`；未做 git 提交。

## 6. 遗留风险与待验证项

1. **dev 模式代理未实测**：本次走后端静态托管 + 生产构建产物；`npm run dev` 的 Vite 代理（`/api → 127.0.0.1:8080`）未在本机浏览器实测，对接自定义端口时需按 §5.3 调整。
2. **控制台无 WebSocket 实时通道**：新消息靠 30s 定时轮询合并首页（仅页面可见时）；未建立 WS 订阅，毫秒级实时性依赖轮询周期（契约 §6 未要求控制台 WS）。
3. **配对码倒计时依赖客户端时钟**：过期判定以服务端 `expires_at` 为准；前端仅按本机时钟递减，时钟明显漂移时倒计时展示可能与服务端略有出入。
4. **HTML 预览固定高度**：`sandbox=""` 下父页面无法读取 iframe 内容高度，采用固定高度（min 360 / 420px）+ 内部滚动，超长 HTML 需在框内滚动查看。
5. **浏览器兼容**：仅在本机 Chromium（Playwright 自带构建）验证；Safari/Firefox 未实测（用到的 CSS 变量、`prefers-color-scheme`、iframe sandbox、`navigator.clipboard` 均为标准特性，风险较低）。
6. **压测数据与临时密码**：联调期间管理员密码经修改流程改为 `acceptpass456`；所用 SQLite 库位于 `%TEMP%\unotify-accept-02`，收尾随临时目录一并删除，仓库 `./data` 未被写入。
7. **资源路径为根绝对路径**：产物引用 `/assets/...` 根路径绝对地址；当前后端同源根路径托管可正常工作，若将来需挂到子路径下访问，需调整 Vite `base` 与服务端静态挂载。
