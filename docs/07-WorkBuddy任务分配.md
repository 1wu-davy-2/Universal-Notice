# 07 · WorkBuddy 任务分配（并发执行）

> 日期：2026-12-27 ｜ 仓库根：`E:\home\Universal Notice\Universal Notice`

## 1. 为什么是"写 MD 让 WorkBuddy 执行"，而不是我直接调它

本机已装 **WorkBuddy 5.13.2**（`D:\软件\WorkBuddy\versions\5.13.2`），它内置了 CodeBuddy Code CLI（v2.185.0，路径 `resources\app.asar.unpacked\cli\bin\codebuddy`，需要设置 `CODEBUDDY_FORCE_LITE_WB_BUNDLE=1` 用自带的 node 启动），并且支持 `-p/--print --output-format json` 非交互模式。我实测：

- `--help` 正常输出（支持 `-p`、`--output-format json|stream-json`、`--permission-mode`、`--session-id` 等）；
- 但用桌面端登录态（`~\.workbuddy\auth\workbuddy-desktop.info` 的 accessToken）通过 `CODEBUDDY_AUTH_TOKEN` 调 CLI，接口返回 **401 Authentication required**——CLI 需要自己独立的登录（交互式 `/login`）。

所以按你给的备选方案走：**4 份自包含 MD 任务包 → 你在 WorkBuddy 里开 4 个会话并行执行 → 完成后我来验收**。

> 如果以后想让我直接调度 WorkBuddy CLI：在终端里跑一次
> `$env:CODEBUDDY_FORCE_LITE_WB_BUNDLE='1'; & "C:\Users\ww\.workbuddy\binaries\node\versions\22.23.4-6\node.exe" "D:\软件\WorkBuddy\versions\5.13.2\resources\app.asar.unpacked\cli\bin\codebuddy" -p "hi"`
> 按提示完成 `/login`，然后告诉我，我就能用 `cbc -p "<任务文件内容>" --output-format json` 并发起 4 个子进程。

## 2. 四个任务包（写路径互不重叠，可并行）

| # | 任务包 | 交付内容 | 独占写入目录 |
|---|---|---|---|
| 01 | `workbuddy/tasks/01-server-core.md` | FastAPI 服务端：REST + WS + SQLite + 测试（pytest 全绿） | `server/` |
| 02 | `workbuddy/tasks/02-android-app.md` | Android App：Kotlin/Compose、前台服务、通知、复制 Activity、Markdown/HTML 渲染、单测 | `android/` |
| 03 | `workbuddy/tasks/03-web-console.md` | React + Vite + TS 控制台（构建必须通过） | `console/` |
| 04 | `workbuddy/tasks/04-sdk-connectors-deploy-ci.md` | Python SDK/CLI、邮箱验证码连接器、Dockerfile/compose/Caddy/systemd、GitHub Actions CI、三篇用户文档 | `sdk/` `connectors/` `deploy/` `Dockerfile` `.dockerignore` `.env.example` `.github/` `docs/03~05` |

**共享只读文件**（任何任务都不许改）：`docs/01`、`docs/02`、`docs/06`、`docs/07`、`contracts/*`、`workbuddy/tasks/*`、根 `README.md`。
**公共红线**：不得 `git add/commit/push`；不得改系统环境；每个任务只在 `workbuddy/reports/` 写自己的报告。

## 3. 怎么开（最省事的做法）

1. 打开 WorkBuddy，**新建 4 个会话**（如果它一次只能跑一个任务，就按 01 → 03 → 04 → 02 的顺序串行，任务之间无依赖，顺序无所谓）。
2. 每个会话把**工作目录**设为 `E:\home\Universal Notice\Universal Notice`（或直接把任务文件里的绝对路径告诉它）。
3. 分别粘贴 `workbuddy/README.md` 里的 4 段提示词（每段只有几行，指向对应任务 MD）。
4. 每个任务完成后，WorkBuddy 会在 `workbuddy/reports/0X-*.md` 写交付报告；确认 4 份报告都在后，回来对我说一句 **"WorkBuddy 跑完了，开始验收"**。

## 4. 并发冲突防线（已写进任务包）

- 目录级独占：任务间没有共同可写文件；公共契约冻结在 `contracts/` 与 `docs/02`。
- 版本/路径/命令全部在任务包里钉死（例如 CI 里 Android 的 Gradle 版本 8.11.1、console 的 `package-lock.json`、server 的 `app.main:app`）。
- 不依赖 git：WorkBuddy 不需要切分支/提交；全部写完后由我统一 `git add` + commit + push（等你建好 GitHub 仓库并给我地址，用本机 SSH key `id_ed25519`，已验证 `ssh -T git@github.com` 可用）。
- 报告必须如实：本机没有 JDK17/Android SDK/Docker，所以 Android 编译、Docker 构建由 **GitHub Actions CI** 验证；WorkBuddy 报告里必须写"未本机验证"。

## 5. 时间与优先级（给 WorkBuddy 的取舍）

- P0（必须完成）：01 服务端全部 + pytest 通过；02 全部代码 + 单测；03 构建通过；04 SDK/连接器单测通过 + CI + Dockerfile/compose + 三篇文档。
- P1（有余力）：SDK 的 Go 示例可编译；console 自动刷新；Android 细节打磨。
- 若某任务卡住（pip/npm 网络、下载 wrapper jar 失败）：写清阻塞原因与已完成的文件，不要留半截产物。

## 6. 验收阶段我会做什么（详见 `docs/06-验收清单.md`）

1. 检查 4 份报告与文件清单，执行 grep 级红线检查（无 token 明文落库、无后台剪贴板 BroadcastReceiver、无 JS 开启的 WebView、无越界修改）。
2. 本机实际跑：`server` 的 `pytest`、`console` 的 `npm run build`、`sdk/connectors` 的 unittest、CLI `--help`。
3. 起本地 uvicorn：登录 → 建来源 → `curl /notify`（text/markdown/html/code/dedup/ntfy）→ 用 Python websockets 客户端验 WS 回放/广播 → 读 `messages`。
4. 建 GitHub 仓库后推送代码，看 Actions：5 个 job（含 Android `assembleDebug`）是否全绿，下载 APK artifact。
5. 把需要真机验证的项（通知、复制、HyperOS 保活）列成一份"手机端 5 分钟验收步骤"给你，你照着在手机上点一遍即可。