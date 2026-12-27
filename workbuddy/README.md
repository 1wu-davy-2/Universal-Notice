# WorkBuddy 启动提示词（复制粘贴用）

> 用法：在 WorkBuddy 里新建 **4 个独立会话**，每个会话的工作目录设为 `E:\home\Universal Notice\Universal Notice`，分别粘贴下面 4 段提示词（整段复制）。4 个任务写路径互不重叠，可以同时跑。跑完后回到豆包对我说「WorkBuddy 跑完了，开始验收」。

---

## 会话 1（服务端）

```
工作目录：E:\home\Universal Notice\Universal Notice

请完整阅读并严格执行任务文件：E:\home\Universal Notice\Universal Notice\workbuddy\tasks\01-server-core.md

执行要求：
1. 先读该任务文件，再读它要求必读的 docs\02-架构与接口契约.md、contracts\openapi.json、contracts\ws-protocol.md。
2. 只能修改 server\ 目录，禁止修改其它目录里的任何文件；禁止执行 git add/commit/push。
3. 必须在本机实际安装依赖并跑通 pytest，把真实输出摘要写进交付报告。
4. 完成后把交付报告写到 E:\home\Universal Notice\Universal Notice\workbuddy\reports\01-server-core.md，格式按任务文件第 5 节。
5. 如果遇到阻塞，如实写进报告，不要伪造结果，不要留半截文件。
```

## 会话 2（Android 客户端）

```
工作目录：E:\home\Universal Notice\Universal Notice

请完整阅读并严格执行任务文件：E:\home\Universal Notice\Universal Notice\workbuddy\tasks\02-android-app.md

执行要求：
1. 先读该任务文件，再读它要求必读的 docs\02-架构与接口契约.md（§5）、contracts\ws-protocol.md、contracts\openapi.json。
2. 只能修改 android\ 目录，禁止修改其它目录里的任何文件；禁止执行 git add/commit/push；禁止安装或修改系统级工具链（本机没有 JDK17/Android SDK，这是已知情况，不要试图安装 Android Studio/SDK）。
3. 按任务文件里钉死的版本与结构编写代码；因为本机不能编译，必须逐文件核对包名、import、依赖坐标，尽量保守、简单。
4. 完成后把交付报告写到 E:\home\Universal Notice\Universal Notice\workbuddy\reports\02-android-app.md，格式按任务文件第 5 节，如实写明"未在本机编译，待 CI 验证"。
```

## 会话 3（Web 控制台）

```
工作目录：E:\home\Universal Notice\Universal Notice

请完整阅读并严格执行任务文件：E:\home\Universal Notice\Universal Notice\workbuddy\tasks\03-web-console.md

执行要求：
1. 先读该任务文件，再读它要求必读的 docs\02-架构与接口契约.md（§0、§3、§6）和 contracts\openapi.json。
2. 只能修改 console\ 目录，禁止修改其它目录里的任何文件；禁止执行 git add/commit/push。
3. 本机没有全局 Node，按任务文件第 4 节把 WorkBuddy 自带 Node 22 加进 PATH，实际执行 npm install、npm run typecheck、npm run build，必须零错误，并把输出摘要写进报告。
4. 完成后把交付报告写到 E:\home\Universal Notice\Universal Notice\workbuddy\reports\03-web-console.md，格式按任务文件第 5 节。
```

## 会话 4（SDK / 连接器 / 部署 / CI / 文档）

```
工作目录：E:\home\Universal Notice\Universal Notice

请完整阅读并严格执行任务文件：E:\home\Universal Notice\Universal Notice\workbuddy\tasks\04-sdk-connectors-deploy-ci.md

执行要求：
1. 先读该任务文件，再读它要求必读的 docs\02-架构与接口契约.md、contracts\openapi.json、docs\01-调研报告.md。
2. 只能写任务文件第 0 节列出的路径（sdk\、connectors\、deploy\、根 Dockerfile、.dockerignore、.env.example、.github\workflows\ci.yml、docs\03~05 三篇文档、自己的报告）；禁止修改 server\、android\、console\、docs\01、docs\02、docs\06、docs\07、contracts\、workbuddy\tasks\、根 README.md；禁止 git add/commit/push。
3. 实际执行任务文件第 6 节的自检命令（SDK/连接器 unittest、--help 等），把真实输出摘要写进报告；本机没有 Docker，不要安装 Docker，如实写"待 CI/服务器验证"。
4. 完成后把交付报告写到 E:\home\Universal Notice\Universal Notice\workbuddy\reports\04-sdk-connectors-deploy-ci.md，格式按任务文件第 7 节。
```

---

## 备注

- 如果 WorkBuddy 一次只能跑一个会话：按 01 → 03 → 04 → 02 的顺序串行即可，四个任务互相没有依赖。
- 四个会话都完成后，检查 `workbuddy\reports\` 下 4 个报告文件都生成且「状态」不是"阻塞"。
- 不要在 WorkBuddy 里执行 `git` 操作；推送与验收由豆包（MainAgent）统一做。