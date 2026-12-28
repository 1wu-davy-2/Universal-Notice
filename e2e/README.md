# e2e · 独立黑盒验收（MainAgent 所有，不属于任何 WorkBuddy 任务）

不读 `server/` 内部代码，只按 `docs/02-架构与接口契约.md` 与 `contracts/ws-protocol.md` 从外部打接口，验证 WorkBuddy 交付是否真的符合契约（130+ 条断言：认证/配对/来源/notify 校验与 dedup/HTML 清洗/ntfy 兼容/消息分页过滤/WS hello 回放 广播 4401/登出，以及 v1.1 的 image/auto 格式、定时提醒、免打扰时段、ntfy Delay/X-Remind-At，v1.2 的长期 API Key 创建/列表/轮换/吊销/推送/默认来源 api/指定 source/X-API-Key 头）。

## 一键跑

```powershell
pwsh -File e2e\run_local.ps1
```

脚本会：用 `server\.venv` 起一个临时 uvicorn（端口 18080、临时数据目录、管理员密码 `acceptpass123`、限流放宽到 300/min）→ 运行 `acceptance.py` → 停进程并清理临时数据目录。退出码 0 表示全部通过。

## 手动跑（对着已启动的服务）

```powershell
server\.venv\Scripts\python.exe e2e\acceptance.py --base http://127.0.0.1:18080 --password acceptpass123
```

> WebSocket 段依赖 `websockets` 库（`uvicorn[standard]` 自带），请用 server 的 venv python 运行本脚本。