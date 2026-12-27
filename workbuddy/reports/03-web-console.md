# 03-web-console 交付报告

- 状态：完成

## 文件清单

全部位于 `console/`（另加本报告）；未改动 `console/` 以外任何已有文件，未执行 `git add/commit/push`。

```
console/
├── index.html                      # lang="zh-CN"，<div id="root">，<title>万能通知 · 控制台</title>，内联 SVG favicon
├── package.json                    # scripts: dev / build(tsc --noEmit && vite build) / preview / typecheck
├── package-lock.json               # lockfileVersion 3（167 个包，已生成，未 git add）
├── tsconfig.json                   # strict + 任务要求全量编译选项，另加 noUnusedLocals/noUnusedParameters/noFallthroughCasesInSwitch
├── vite.config.ts                  # @vitejs/plugin-react；server.port=5173；proxy /api → http://127.0.0.1:8080；build.outDir=dist
└── src/
    ├── main.tsx                    # createRoot + StrictMode
    ├── App.tsx                     # BrowserRouter + RequireAuth 路由守卫（无 token → /login；/login、/、/sources、/settings、*）
    ├── api.ts                      # fetch 封装：base ""；自动 Authorization: Bearer <token>；解析 {error:{code,message,details}}；204 处理；401 → 清 token + 跳 /login；ApiError/errorMessage
    ├── types.ts                    # Source / Message / Action / MessageList / PairingCode / Me / 请求响应等（与 openapi.json 字段一致）
    ├── format.ts                   # 新增纯函数模块：previewText(body, format)（md 去标记 / html 去标签 / 文本折叠空白）、本地时区时间格式、优先级文案与配色
    ├── styles.css                  # 纯手写 CSS：CSS 变量 + prefers-color-scheme 深色（#F7F8FA/#FFF ↔ #0F1115/#171A21），主色 #2563EB，圆角 12px，细边框轻阴影，≤860px 单列，无任何 UI 框架/Tailwind
    ├── components/
    │   ├── Layout.tsx              # 顶栏：Logo「万能通知」+ 收件箱/来源/设置 导航 + 右侧退出（POST /auth/logout，失败也清理）
    │   ├── MessageDetail.tsx       # 详情：来源/时间/格式/优先级 chips、tags、actions(copy/open，仅允许 http/https)、四种 format 渲染、标为未读、删除（confirm）、已读状态
    │   ├── HtmlPreview.tsx         # <iframe sandbox="" srcDoc={html} title="HTML 内容">（空 sandbox，无 allow-scripts；min-height 360、高度 420、内部滚动）
    │   ├── TokenModal.tsx          # 明文 Token 一次展示：role="dialog" + aria-modal、Esc/点遮罩关闭、复制按钮、警告「只显示这一次，请立即复制保存。」
    │   └── CopyButton.tsx          # navigator.clipboard.writeText（仅安全上下文）→ 失败回退 textarea + execCommand('copy')；成功显示「已复制」/失败显示「复制失败」
    └── pages/
        ├── LoginPage.tsx           # 用户名+密码登录、错误提示（401 →「用户名或密码错误」，429 →「尝试过于频繁」）、提交中禁用、表单回车提交、已登录访问 /login 自动跳 /
        ├── InboxPage.tsx           # 工具条（刷新/来源下拉/仅未读/搜索回车或按钮/全部标为已读）；列表 30 条 + 加载更多(before_seq=最后一条.seq)；空态/错误重试；选中取详情并自动已读；删除后选中下一条；窄屏列表↔详情切换；30s 自动刷新（仅页面可见）
        ├── SourcesPage.tsx         # 列表（图标/名称/slug/默认优先级/启用状态/token_prefix/创建时间/操作）；新建表单（TokenModal 一次明文）；编辑弹窗（name/icon/color/default_priority）；启用/停用；轮换 Token（确认→TokenModal）；删除（确认提示级联删除消息）
        └── SettingsPage.tsx        # 账号信息（/auth/me：username、server_version，另显示 id、ws_path）；配对码（大号 6 位 + mm:ss 倒计时 + 到期变灰/禁用复制 + 重新生成）；curl 接入示例（location.origin + uns_你的Token，带复制）；修改密码（≥8 位、确认一致，成功提示「已修改，其它设备需重新登录」）；退出登录
```

> 说明：`src/format.ts` 是任务文件「文件结构」之外新增的 1 个纯函数工具模块（用于 `previewText`、时间格式化、优先级映射），不属于契约偏差。

## 自检结果

环境：`PATH` 前置 `C:\Users\ww\.workbuddy\binaries\node\versions\22.23.4-6`（Node **v22.23.4**，npm **10.5.0**）。

**1) 安装依赖 — 通过**

```
> npm install --no-audit --no-fund --registry=https://registry.npmmirror.com
added 167 packages in 54s
```

**2) 类型检查 — 通过（零错误）**

```
> npm run typecheck
> tsc --noEmit
（无任何输出，exit 0）
```

**3) 生产构建 — 通过（零错误）**

```
> npm run build
> tsc --noEmit && vite build
vite v5.4.11 building for production...
✓ 295 modules transformed.
dist/index.html                   0.90 kB │ gzip:   0.60 kB
dist/assets/index-CkRl7RYs.css   19.78 kB │ gzip:   4.71 kB
dist/assets/index-ClTxfnDz.js   377.09 kB │ gzip: 119.18 kB
✓ built in 3.45s
```

产物已生成：`console/dist/index.html`（引用 `/assets/index-ClTxfnDz.js`、`/assets/index-CkRl7RYs.css`）与 `console/dist/assets/*`。

**4) `npm ci`（模拟 CI）— 通过**

第一次 `npm ci` 在删除旧 `node_modules` 时被本机环境的 reclaim 包装器 `genie-trash` 超时打断（`[safe-delete] spawnSync ...genie-trash... ETIMEDOUT`，与项目代码无关）；`rm -rf node_modules` 后重新执行 `npm ci --no-audit --no-fund --registry=https://registry.npmmirror.com` 成功：`added 167 packages in 17s`，随后 typecheck/build 复测仍全部零错误。

**5) 浏览器冒烟测试（额外自检，非必做）— 22/22 步通过**

用临时目录（系统 Temp，不在仓库内）中的 Node mock API（按 openapi.json 口径实现全部 session/消息/来源/认证接口）+ `npm run dev` + Playwright 驱动本机 Chromium 做了真实交互测试，全程 **0 个 pageerror、0 个非预期 console error**：

- 未登录访问 `/` → 重定向 `/login`；空表单提示；错误密码显示「用户名或密码错误」；正确登录写入 `localStorage["unotify_token"]` 并进入收件箱
- 首屏 30 条；加载更多后 45 条且按钮隐藏；标记「(无标题)」显示正常
- Markdown 消息：粗体/标题/列表/表格/引用/行内代码/围栏代码/链接渲染正常；tags、copy/open actions（`target=_blank` + `rel="noopener noreferrer"`）正常；选中后自动调 `read` 且未读蓝点消失、显示「已读于 …」
- HTML 消息：`iframe` 的 `sandbox` 属性为 `""`，内嵌的 `<script>` 被阻止（未执行、未改写 DOM）
- code 消息：`pre.code-block` + 复制按钮；text 消息：`white-space: pre-wrap`
- 来源筛选 / 仅未读 / 搜索（回车触发 `q=`）/ 清空筛选；全部标为已读（成功提示 + 蓝点全清）
- 标为未读（蓝点恢复、按钮转为禁用）；删除（确认框 → 列表少 1 条 → 自动选中原下一条）
- 刷新保留当前选中；来源页新建（TokenModal 一次性明文 + 复制）、Esc 关闭、编辑弹窗保存、停用/启用、轮换 Token（新明文弹窗）、删除（确认文案明确提示级联删除消息）
- 设置页：账号信息、curl 示例含 `location.origin`/`uns_你的Token`、配对码显示 `482 913` 且倒计时递减、到期后变灰并禁用复制、旧密码错误提示、改密成功提示、退出登录清 token 回 `/login`
- 移动端 390×844：未选中只显示列表、点开后只显示详情并出现「← 返回列表」、返回可回到列表，页面无横向溢出
- 深色模式（prefers-color-scheme: dark）：背景 `rgb(15, 17, 21)` 生效，收件箱/来源页截图核对正常，桌面端无横向溢出

> 冒烟测试过程中发现并修复了 1 个真实缺陷：`MessageDetail` 的「标为未读」在成功后未复位 `busyAction`，按钮会一直停留在「处理中…」禁用态；已改为 `try/finally` 复位，并复测通过。

## 是否提交了 package-lock.json

- 文件已生成并在 `console/package-lock.json`（lockfileVersion 3，含完整 `integrity`）。
- 未执行 `git add/commit`（按任务要求，由主 Agent 统一提交）；提交时请确保包含该文件，CI 的 `npm ci` 依赖它。
- 为兼容 CI，lockfile 里 214 条 `resolved` 主机已从镜像源（npmmirror）规范化为 `https://registry.npmjs.org`（内容哈希不变）；本机 npm 配置了 `replace-registry-host=npmjs`，安装时会自动替换回本地配置的镜像源，已实测 `npm ci` 正常。

## 与契约的偏差

- **无功能性偏差**：所有接口路径/方法/请求体/查询参数/响应字段严格按 `contracts/openapi.json` 与 `docs/02` §3 使用；Token 键名 `localStorage["unotify_token"]`、401 处理、路由（`/login`、`/`、`/sources`、`/settings`）、构建产物 `console/dist` 与 `/assets/...` 绝对资源路径均符合 §6。
- **依赖差异（按任务文件执行）**：`docs/02` §6 列了 `dompurify@3`，但任务文件 03 §1 的依赖清单未包含它，并明确「HTML 用 iframe sandbox 渲染，不需要 DOMPurify」；实际未引入 DOMPurify，HTML 渲染采用 `<iframe sandbox="" srcDoc>`（无 `allow-scripts`、无 `allow-same-origin`）。
- **少量增强（不改变契约）**：详情页在 `click_url` 为 http/https 时额外显示「相关链接 ↗」（`target=_blank` + `noopener noreferrer`）；收件箱实现了可选的 30s 自动刷新（仅页面可见时合并第一页）；设置页额外展示了用户 ID 与 `ws_path`；错误码 429 登录场景显示「尝试过于频繁，请稍后再试」。

## 风险点 / 待联调项

1. **未连真实后端**：全部页面仅对按契约实现的 mock API 联调过；真实 `server/` 的错误 `message` 文案、422 `details` 结构、`Retry-After` 头、限流 429 的具体响应尚未联调。前端对 422/409/429 等一律优先展示服务端 `error.message`，无 message 时回退到内置中文提示。
2. **401 的全局处理**：任何带会话的请求返回 401 都会清 token 并 `location.replace('/login')`（符合 §6）。如果服务端在「修改密码」时用 401 表示「旧密码错误」而不是 422/400，用户会被登出——请服务端确认此场景返回 422 `validation_error`（契约 §3.1 的 401 仅表示会话失效，前端按此实现）。
3. **列表/详情以 `GET /messages/{id}` 为准**：选中后会用详情接口返回值覆盖列表项（`read_at` 采取「非空优先」合并，避免乐观已读被旧值回滚）；若真实服务端 `GET /messages/{id}` 404，会从列表移除该条并提示「该消息不存在或已被删除」。
4. **配对码过期后**：仅在前端置灰、禁用复制并显示「已过期，请重新生成」，不会自动调用任何接口；以服务端 `expires_at` 为准，依赖客户端时钟基本准确。
5. **HTML 预览高度**：`sandbox=""` 下父页面无法读取 iframe 内容高度，故采用固定 420px（`min-height: 360px`）+ iframe 内部滚动，长 HTML 需在框内滚动查看。
6. **文案依赖**：设置页 curl 示例中的 `uns_你的Token`、`mail` 为占位符（按任务文件要求），实际使用时需替换为真实 Token 与 slug。
7. **CI 环境**：本机 `npm ci` 第二次（node_modules 已存在时）因 Windows 环境的 `genie-trash` safe-delete 超时失败过一次，属于本机 npm 包装层问题；Linux CI 上应无此问题，但建议 CI 缓存策略与 `npm ci` 首次运行结果以实际流水线为准。
8. **浏览器兼容**：仅在本机 Chromium（Playwright 自带构建）验证；未在 Safari/Firefox 实测（用到的 `color-mix` 未采用、`backdrop-filter` 未采用，CSS 变量、`prefers-color-scheme`、`iframe sandbox`、`navigator.clipboard` 均为标准特性，风险较低）。
