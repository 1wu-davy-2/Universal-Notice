# 任务 03 · Web 控制台（React 18 + Vite 5 + TypeScript）

> 你是 WorkBuddy 执行者。本任务是「万能通知 Universal Notice」的浏览器控制台，由服务端同源托管（`/`）。**先读契约再动手。**

## 0. 工作目录与必读

- 仓库根：`E:\home\Universal Notice\Universal Notice`（下称 `<根>`）
- 必读（只读）：`<根>\docs\02-架构与接口契约.md`（§0、§3、§6）、`<根>\contracts\openapi.json`
- 只能写：`<根>\console\**` 和 `<根>\workbuddy\reports\03-web-console.md`
- 禁止：改其它目录 / `docs/` / `contracts/` / 根 `README.md`；`git add/commit/push`；不要往 `server/` 里拷东西（Docker 构建时由任务 04 的 Dockerfile 拷贝 `console/dist`）。

## 1. 技术栈与文件结构

```
console/
├── package.json        # scripts: dev="vite" / build="tsc --noEmit && vite build" / preview="vite preview" / typecheck="tsc --noEmit"
├── package-lock.json   # 必须提交（CI 用 npm ci）
├── tsconfig.json       # 单个 tsconfig 即可：strict:true, noEmit:true, jsx:"react-jsx", module:"ESNext", moduleResolution:"bundler", target:"ES2020", lib:["ES2020","DOM","DOM.Iterable"], types:["vite/client"], skipLibCheck:true, esModuleInterop:true, isolatedModules:true, include:["src"]（不要用 project references / tsc -b，少出错）
├── vite.config.ts      # plugins:[react()]; server:{port:5173, proxy:{"/api":"http://127.0.0.1:8080"}}; build:{outDir:"dist"}
├── index.html          # <div id="root">, <title>万能通知 · 控制台</title>, lang="zh-CN"
└── src/
    ├── main.tsx
    ├── App.tsx          # BrowserRouter + 路由守卫（无 token → /login）
    ├── api.ts           # fetch 封装：base ""，自动带 Authorization；解析 {error:{code,message}}；401 → 清 token 跳 /login
    ├── types.ts         # Source / Message / Action / MessageList / PairingCode / Me 等
    ├── styles.css       # 纯手写 CSS（CSS 变量 + prefers-color-scheme: dark）；无 UI 框架/无 Tailwind
    ├── components/
    │   ├── Layout.tsx       # 顶栏：Logo「万能通知」+ 导航（收件箱 / 来源 / 设置）+ 右侧退出；内容区 <Outlet/>
    │   ├── MessageDetail.tsx # 详情（按 format 渲染 + actions + 已读/删除）
    │   ├── HtmlPreview.tsx   # <iframe sandbox="" srcDoc={html} title="HTML 内容" />（禁脚本，高度自适应或 min-height 360 + 滚动）
    │   ├── TokenModal.tsx    # 展示明文 Token（仅一次）+ 复制按钮 + 关闭
    │   └── CopyButton.tsx    # navigator.clipboard.writeText，失败回退 textarea+execCommand；成功显示「已复制」
    └── pages/
        ├── LoginPage.tsx
        ├── InboxPage.tsx
        ├── SourcesPage.tsx
        └── SettingsPage.tsx
```

**依赖（版本以此为准）**：
`react@18.3.1`、`react-dom@18.3.1`、`react-router-dom@6.28.0`、`react-markdown@9.0.1`、`remark-gfm@4.0.0`
devDeps：`vite@5.4.11`、`@vitejs/plugin-react@4.3.4`、`typescript@5.6.3`、`@types/react@18.3.12`、`@types/react-dom@18.3.1`
（HTML 用 iframe sandbox 渲染，**不需要** DOMPurify。）

## 2. 页面与行为

### 2.1 登录 `/login`
- 用户名 + 密码 → `POST /api/v1/auth/login` → 存 `localStorage["unotify_token"]` → 跳 `/`。
- 显示服务器返回的错误信息（401 → "用户名或密码错误"）。提交中禁用按钮、回车提交。

### 2.2 收件箱 `/`（核心）
- 顶部工具条：刷新按钮、来源下拉筛选（全部 + `/sources` 列表）、"仅未读"复选框、搜索框（回车/点按钮触发 `q=`）、"全部标为已读"按钮（`POST /messages/read-all`，带当前 source_id 可选）。
- 布局：≥860px 左右分栏（左列表 380px 滚动 + 右详情）；窄屏上下堆叠（点列表项展开详情，带返回）。
- 列表：`GET /messages?limit=30[&before_seq=&source_id=&unread=1&q=]`；每项显示：来源 emoji+名称、时间（本地时区 `MM-DD HH:mm`）、标题（空则显示"(无标题)"）、两行摘要（markdown 去标记 / html 去标签 / 纯文本，用纯函数 `previewText(body, format)`）、未读蓝点、优先级色条（priority≥4 红色/橙色）；底部"加载更多"（用 `before_seq = 最后一条.seq`，`has_more=false` 时隐藏）；空态；出错提示条 + 重试。
- 选中消息：调 `GET /messages/{id}` 取完整内容（列表里的 body 已完整，可直接用；以列表数据为准亦可）→ 若未读则自动 `POST /messages/{id}/read` 并更新列表未读点。
- 详情（`MessageDetail`）：标题、来源、时间、tags chips；actions 按钮（`copy` → CopyButton；`open` → 新窗口 `noopener,noreferrer`）；正文渲染：
  - `text`：`white-space: pre-wrap` 的 `<div>`；
  - `markdown`：`<ReactMarkdown remarkPlugins={[remarkGfm]}>{body}</ReactMarkdown>`（外层加 `.md` 样式：标题/代码块/表格/引用/链接）；
  - `html`：`<HtmlPreview html={body} />`（`<iframe sandbox="" srcDoc={...}>`，**禁止**加 `allow-scripts`）；
  - `code`：`<pre class="code-block">` + 复制按钮。
  - 底部按钮：标为未读（`POST /messages/{id}/unread`）/ 删除（`DELETE /messages/{id}`，确认后从列表移除并选中下一条）。
- 可做 30s 自动刷新（页面可见时）——可选，非必须。

### 2.3 来源 `/sources`
- 列表（表格或卡片）：图标、名称、slug、优先级、启用状态、`token_prefix`、创建时间；操作：编辑、启用/停用（`PATCH enabled`）、轮换 Token（确认 → `POST /sources/{id}/rotate-token` → `TokenModal` 展示一次性明文）、删除（二次确认，提示会级联删除消息 → `DELETE /sources/{id}`）。
- 新建表单：名称（必填）、slug（可选，提示 `[a-z0-9-]`）、图标（emoji 输入，默认 🔔）、颜色（`<input type="color">`）、默认优先级（select：min/low/default/high/urgent）。`POST /sources` 成功 → 关闭表单、刷新列表、`TokenModal` 展示 `token`（提示"只显示这一次，请立即复制保存"）。
- 编辑：弹窗或行内表单改 name/icon/color/default_priority → `PATCH /sources/{id}`。

### 2.4 设置 `/settings`
- 账号信息：`GET /api/v1/auth/me` 显示用户名、`server_version`。
- 配对码：按钮"生成配对码" → `POST /api/v1/auth/pairing-code` → 大号显示 6 位 `code` + 倒计时 `mm:ss`（用 `expires_at`；到 0 变灰不可用）；提示"在手机 App 登录页选择『配对码』输入"。
- 接入示例：显示 `curl` 命令（用 `location.origin` 与占位 Token `uns_你的Token`、占位 slug `mail`）：
  `curl -X POST '<origin>/api/v1/notify' -H 'Authorization: Bearer uns_你的Token' -H 'Content-Type: application/json' -d '{"title":"测试","body":"**你好**，世界","format":"markdown","priority":"high","code":"123456"}'`
  带复制按钮。
- 修改密码：旧密码 + 新密码(≥8) + 确认 → `POST /api/v1/auth/password` → 成功提示"已修改，其它设备需重新登录"（当前 token 仍有效）。
- 退出登录：`POST /api/v1/auth/logout`（失败也继续）→ 清 localStorage → `/login`。

## 3. 体验与质量要求
- `tsconfig` strict；不用 `any` 逃避类型（确需用 `unknown` + 收窄）；所有 fetch 有 loading/error 处理。
- 视觉：干净克制的工具风（参考 Linear / Vercel 的留白与层级），主色 `#2563EB`，浅色背景 `#F7F8FA`/白卡片，深色背景 `#0F1115`/`#171A21` 卡片；系统字体栈；卡片圆角 12px、细边框、轻阴影；不要花哨渐变/大图/营销文案。
- 响应式：≤860px 单列；顶栏导航可换行。
- 可访问性：按钮用 `<button>`、表单 label、弹窗 `role="dialog"` + Esc 关闭。

## 4. 本机自检（必须执行并写进报告）

本机没有全局 Node，但 WorkBuddy 自带 Node 22：
```powershell
$env:Path = "C:\Users\ww\.workbuddy\binaries\node\versions\22.23.4-6;$env:Path"
cd "E:\home\Universal Notice\Universal Notice\console"
npm install --no-audit --no-fund            # 慢就加 --registry=https://registry.npmmirror.com
npm run typecheck
npm run build
```
要求：`typecheck` 与 `build` **零错误**，生成 `console/dist/index.html` 与 `console/dist/assets/*`；把命令输出摘要写进报告。若 `npm install` 因网络失败，如实写阻塞并给出报错。

## 5. 完成报告（`<根>\workbuddy\reports\03-web-console.md`）

```markdown
# 03-web-console 交付报告
- 状态：完成 / 部分完成 / 阻塞
- 文件清单
- 自检结果：typecheck / build 输出摘要（通过/失败）
- 是否提交了 package-lock.json：
- 与契约的偏差：
- 风险点 / 待联调项（例如：未连真实后端点过）
```