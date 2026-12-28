# SDK 与示例（`sdk/`）

万能通知 Universal Notice 的接入工具。接入需要两样东西：**服务地址**（如 `https://notice.example.com`）和**推送凭证**——要么是来源 Token（`uns_` 开头，控制台「来源」页创建，只显示一次），要么是长期 API Key（`unk_` 开头，控制台「API Key」页创建，只显示一次）；二者互斥。

```
sdk/
├── python/
│   ├── unotify.py       # 单文件 Python SDK + CLI（纯标准库，Python ≥ 3.8）
│   └── test_unotify.py  # 64 个 unittest（本地 http.server 桩）
├── examples/
│   ├── send.sh          # bash + curl
│   ├── send.mjs         # Node 18+ 原生 fetch
│   └── send.go          # Go 标准库 net/http（单文件 package main）
└── README.md
```

## 1. 准备

```bash
export UNOTIFY_URL="https://notice.example.com"     # 本地调试：http://127.0.0.1:8080
export UNOTIFY_TOKEN="uns_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
# 或用长期 API Key（与 UNOTIFY_TOKEN 互斥）：
export UNOTIFY_API_KEY="unk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
export UNOTIFY_SOURCE="github"                       # 可选：归属来源 slug，仅 API Key 推送有效
# v1.3 可选：推送级来源展示覆盖（环境变量同名 UNOTIFY_SOURCE_NAME / UNOTIFY_SOURCE_ICON_SVG / UNOTIFY_SOURCE_COLOR）
export UNOTIFY_SOURCE_NAME="部署机器人"
export UNOTIFY_SOURCE_COLOR="#2563EB"
```

Windows PowerShell：

```powershell
$env:UNOTIFY_URL="https://notice.example.com"
$env:UNOTIFY_TOKEN="uns_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
# 或：$env:UNOTIFY_API_KEY="unk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
# 可选：$env:UNOTIFY_SOURCE="github"
```

先自检 Token（失败退出码 1，不会发消息）：

```bash
python sdk/python/unotify.py ping
# ✓ Token 有效 · 来源 #1「邮箱验证码」 slug=mail  enabled=True
```

也可以不装 Python，直接用 curl 自检：`curl -H "Authorization: Bearer $UNOTIFY_TOKEN" $UNOTIFY_URL/api/v1/notify/ping`。

### 长期 API Key 推送（v1.2）

API Key 适合放在脚本、CI 或服务器上长期推送；它**不能**登录控制台。创建/轮换时明文只展示一次，服务端仅存哈希。

```python
from unotify import UnotifyClient

client = UnotifyClient(
    "https://notice.example.com",
    api_key="unk_xxx",        # 或环境变量 UNOTIFY_API_KEY
    source="github",          # 可选：归属来源 slug；不传则归入默认「API 推送」来源
)
client.send(title="部署完成", body="v1.2 已上线")
```

CLI：

```bash
python sdk/python/unotify.py send --api-key unk_xxx --source github \
  --title "部署完成" --body "v1.2 已上线"
# 或用环境变量：UNOTIFY_API_KEY / UNOTIFY_SOURCE
```

curl 等价写法（`Authorization: Bearer` 与 `X-API-Key` 头二选一）：

```bash
curl -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer unk_xxx" \
  -H "Content-Type: application/json" \
  -d '{"title":"部署完成","body":"v1.2 已上线","source":"github"}'
```

### 推送级来源展示覆盖（v1.3，SDK `__version__ 1.3.0`）

每条推送可选 `source_name` / `source_icon_svg` / `source_color`，**只覆盖该条消息的展示来源**，不改来源档案；来源 Token（`uns_`）与 API Key（`unk_`）推送均生效，归属逻辑不变。

```python
from unotify import UnotifyClient

client = UnotifyClient(
    "https://notice.example.com",
    token="uns_xxx",            # 或 api_key="unk_xxx"
    source_name="部署机器人",
    source_icon_svg="<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 24 24\"><path d=\"M4 20V4l16 16V4\" fill=\"none\" stroke=\"#2563EB\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg>",
    source_color="#2563EB",
)
client.send(title="部署完成", body="v1.3 已上线")
```

CLI：

```bash
python sdk/python/unotify.py send --source-name "部署机器人" \
  --source-icon-svg-file icon.svg --source-color "#2563EB" \
  --title "部署完成" --body "v1.3 已上线"
```

- 三个参数仅在提供（非 `None`）时进入 payload；`--source-icon-svg-file` 读取文件文本作为 `source_icon_svg`，文件缺失 / 读取失败 → stderr 报错 + exit 1；
- `source_icon_svg` 需在服务端 SVG 白名单内、≤4096 字符；`source_color` 为 `#RRGGBB`；非法值服务端返回 422。

## 2. 库用法（Python）

```python
import sys
sys.path.insert(0, "sdk/python")          # 或把 sdk/python 加进 PYTHONPATH
from unotify import UnotifyClient, UnotifyError

client = UnotifyClient("https://notice.example.com", "uns_xxx")   # 或 UnotifyClient.from_env()

try:
    res = client.send_code("482913", title="GitHub 登录验证码", source_hint="GitHub")
    print(res)                             # {'id': '01JCX...', 'seq': 42, 'updated': False, ...}
except UnotifyError as e:
    print(e.status, e.code, e.message, e.details)
```

| 方法 | 说明 |
|---|---|
| `UnotifyClient(base_url, token=None, *, api_key=None, source=None, source_name=None, source_icon_svg=None, source_color=None, timeout=...)` | 构造客户端（`token` 与 `api_key` 互斥；`source` 为可选归属来源 slug，仅 API Key 推送写入 body；`source_name` / `source_icon_svg` / `source_color` 为 v1.3 推送级展示覆盖，仅非 None 进 payload；`base_url` 末尾斜杠自动去掉，不写协议默认补 `http://`） |
| `.send(**fields) -> dict` | 调用 `POST /api/v1/notify`，字段同契约（值为 `None` 的忽略；别名 `click`→`click_url`、`ttl`→`ttl_seconds`） |
| `.send_code(code, title="验证码", source_hint=None, ttl_seconds=600)` | Markdown 正文 + `priority=high` + `code` + 「复制验证码」动作 + TTL |
| `.send_report_file(path, title, format="markdown", priority="default")` | 读 UTF-8 文件作为正文（日报/周报） |
| `.ping() -> dict` | `GET /api/v1/notify/ping`，校验 Token |
| `UnotifyError` | `.status / .code / .message / .details`；非 2xx 与连接失败都会抛出 |

## 3. CLI 速查

```bash
python sdk/python/unotify.py --help          # 完整中文说明 + 示例
python sdk/python/unotify.py ping
python sdk/python/unotify.py send --title "备份完成" --body "磁盘备份 **成功**" --format markdown --priority default
python sdk/python/unotify.py send --title "AI 日报 · 12-27" --body-file report.md --format markdown
cat report.md | python sdk/python/unotify.py send --title "日报" --body-file - --format markdown
python sdk/python/unotify.py send --title "图片通知" --format image --body https://example.com/a.png
python sdk/python/unotify.py send --title "自动格式" --body "**加粗**" --format auto
python sdk/python/unotify.py send --title "延时提醒" --body "备份完成" --remind-after-seconds 600
python sdk/python/unotify.py send --title "每日提醒" --body "下午 3 点上线" --remind-time 09:00
python sdk/python/unotify.py test            # 内置测试通知（标题「万能通知 · 测试」，code=123456）
```

`send` 参数：`--title`、`--body` / `--body-file PATH`（`-` 读 stdin，与 `--body` 互斥）、`--format {text,markdown,html,code,image,auto}`（`image` 的 `body` 为图片 URL；`auto` 由服务端解析）、`--priority {min,low,default,high,urgent,1..5}`、`--tag`（多次或逗号分隔）、`--code`、`--copy "标签=值"`（多次；省略标签如 `--copy 482913` → 「复制验证码」）、`--click URL`、`--dedup-key KEY`、`--ttl SECONDS`、定时提醒（三者互斥）`--remind-at ISO8601` / `--remind-after-seconds SECONDS`（1..2592000）/ `--remind-time HH:MM`、v1.3 推送覆盖 `--source-name` / `--source-icon-svg-file PATH` / `--source-color`、`--json`。
全局参数 `--url` / `--token` / `--api-key` / `--source` 优先于环境变量 `UNOTIFY_URL` / `UNOTIFY_TOKEN` / `UNOTIFY_API_KEY` / `UNOTIFY_SOURCE`，可写在子命令前或后；`--source-name` / `--source-icon-svg-file` / `--source-color` 同理（可选环境变量 `UNOTIFY_SOURCE_NAME` 等）。`--token`（含 `UNOTIFY_TOKEN`）与 `--api-key`（含 `UNOTIFY_API_KEY`）同时给出会报错退出。
退出码：`0` 成功；`1` 网络错误或服务端返回非 2xx（错误解析 `{"error":{...}}` 打印到 stderr）；`2` 参数错误。

## 4. 五个场景配方

> 下面每个场景都给 **curl** 与 **Python** 两种写法，并假设 `UNOTIFY_URL`、`UNOTIFY_TOKEN` 已导出。

### 场景 1 · 邮箱验证码（`code` + 高优先级 + 复制按钮 + 10 分钟过期）

```bash
curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer $UNOTIFY_TOKEN" \
  -H "Content-Type: application/json; charset=utf-8" \
  -d '{
    "title": "GitHub 登录验证码",
    "body": "您的验证码是 **482913**，10 分钟内有效。",
    "format": "markdown",
    "priority": "high",
    "tags": ["验证码", "github"],
    "code": "482913",
    "actions": [{"type": "copy", "label": "复制验证码", "value": "482913"}],
    "click_url": "https://github.com/login",
    "ttl_seconds": 600
  }'
```

```python
from unotify import UnotifyClient
client = UnotifyClient.from_env()
client.send_code("482913", title="GitHub 登录验证码", source_hint="GitHub")
# 完整字段版：
client.send(
    title="GitHub 登录验证码",
    body="您的验证码是 **482913**，10 分钟内有效。",
    format="markdown", priority="high", tags=["验证码", "github"],
    code="482913",
    actions=[{"type": "copy", "label": "复制验证码", "value": "482913"}],
    click_url="https://github.com/login", ttl_seconds=600,
)
```

CLI 等价写法：`python sdk/python/unotify.py send --title "GitHub 登录验证码" --body "您的验证码是 **482913**，10 分钟内有效。" --format markdown --priority high --code 482913 --tag 验证码,github --click https://github.com/login --ttl 600`
说明：给了 `code` 但没有 copy 动作时，服务端会自动补 `{"type":"copy","label":"复制验证码","value":"<code>"}`；显式写 `actions` 更可控（可改标签）。

### 场景 2 · Bot 生成的 API Key / 长密钥（`format:"code"` 一键复制）

```bash
curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer $UNOTIFY_TOKEN" \
  -H "Content-Type: application/json; charset=utf-8" \
  -d '{
    "title": "OpenAI 新 API Key",
    "body": "sk-proj-3f9a...c21d\n\n仅本次展示，请立即保存。",
    "format": "code",
    "priority": "high",
    "tags": ["密钥", "openai"],
    "code": "sk-proj-3f9a...c21d",
    "actions": [
      {"type": "copy", "label": "复制 API Key", "value": "sk-proj-3f9a...c21d"},
      {"type": "open", "label": "打开控制台", "value": "https://platform.openai.com/api-keys"}
    ],
    "ttl_seconds": 86400
  }'
```

```python
from unotify import UnotifyClient
client = UnotifyClient.from_env()
key = "sk-proj-3f9a...c21d"
client.send(
    title="OpenAI 新 API Key",
    body=key + "\n\n仅本次展示，请立即保存。",
    format="code", priority="high", tags=["密钥", "openai"], code=key,
    actions=[
        {"type": "copy", "label": "复制 API Key", "value": key},
        {"type": "open", "label": "打开控制台", "value": "https://platform.openai.com/api-keys"},
    ],
    ttl_seconds=86400,
)
```

CLI：`python sdk/python/unotify.py send --title "OpenAI 新 API Key" --body-file key.txt --format code --priority high --copy "复制 API Key=<key>" --ttl 86400`
说明：`format:"code"` 让你在 App 详情页看到等宽代码块 + 一个「复制」按钮；`actions[].label` ≤ 20 字符、`value` ≤ 1024；`open` 动作只允许 http/https。

### 场景 3 · AI 日报（Markdown 文件）

```bash
# 用 heredoc 避免转义，--data-binary @- 从 stdin 读 JSON
python3 - <<'PY' | curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
      -H "Authorization: Bearer $UNOTIFY_TOKEN" -H "Content-Type: application/json; charset=utf-8" --data-binary @-
import json, os
body = open("report.md", encoding="utf-8").read()
print(json.dumps({"title": "AI 日报 · 12-27", "body": body, "format": "markdown",
                  "priority": "default", "tags": ["日报", "AI"]}, ensure_ascii=False))
PY
```

```python
from unotify import UnotifyClient
client = UnotifyClient.from_env()
client.send_report_file("report.md", title="AI 日报 · 12-27")           # format=markdown（默认）
client.send_report_file("report.md", title="AI 日报 · 12-27", priority="low")
```

CLI：`python sdk/python/unotify.py send --title "AI 日报 · 12-27" --body-file report.md --format markdown`
说明：正文上限 `UNOTIFY_MAX_BODY_BYTES`（默认 65536 字节 UTF-8），超了返回 413；Markdown 在 App / 控制台按 GFM 渲染（表格、代码块、列表）。

### 场景 4 · 周报 HTML（服务端白名单清洗）

```bash
curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer $UNOTIFY_TOKEN" \
  -H "Content-Type: application/json; charset=utf-8" \
  -d '{
    "title": "周报 · 第 52 周",
    "body": "<h2>本周完成</h2><ul><li><b>3</b> 个需求上线</li><li>故障 0 次</li></ul><p>详见 <a href=\"https://example.com/weekly/52\">周报原文</a></p>",
    "format": "html",
    "priority": "default",
    "tags": ["周报"]
  }'
```

```python
from unotify import UnotifyClient
client = UnotifyClient.from_env()
html = """<h2>本周完成</h2><ul><li><b>3</b> 个需求上线</li><li>故障 0 次</li></ul>
<p>详见 <a href="https://example.com/weekly/52">周报原文</a></p>"""
client.send(title="周报 · 第 52 周", body=html, format="html", tags=["周报"])
# 或者：client.send_report_file("weekly.html", title="周报 · 第 52 周", format="html")
```

CLI：`python sdk/python/unotify.py send --title "周报 · 第 52 周" --body-file weekly.html --format html`
说明：`format:"html"` 入库前用白名单清洗（`nh3`）：允许 `p br strong b em i u s ul ol li h1 h2 h3 h4 blockquote pre code a hr table thead tbody tr th td span div`；只保留 `a[href]`（仅 http/https/mailto，自动加 `rel="noopener noreferrer"`）与 `title` 属性；`script/style/iframe/on* / style` 一律删除。App 端 WebView 还禁用了 JS，双重防线。不要指望 `<style>`、内联 `style`、`<img>`、`<table>` 的 width 等保留。

### 场景 5 · 监控告警（`dedup_key` 原地更新 + `ttl_seconds` 自动过期）

```bash
# 第一次：新增（201，updated=false，seq=42）
curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer $UNOTIFY_TOKEN" -H "Content-Type: application/json" \
  -d '{"title":"⚠️ 磁盘告警","body":"`/data` 使用率 **92%**（阈值 85%）","format":"markdown",
       "priority":"urgent","tags":["告警","磁盘"],"dedup_key":"disk:/data",
       "click_url":"https://grafana.example.com/d/disk","ttl_seconds":3600}'
# 告警持续：再次推送同一个 dedup_key（200，updated=true，id/seq 不变，read_at 清空，App 里同一条通知更新）
curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer $UNOTIFY_TOKEN" -H "Content-Type: application/json" \
  -d '{"title":"⚠️ 磁盘告警","body":"`/data` 使用率 **95%**（阈值 85%）","format":"markdown",
       "priority":"urgent","tags":["告警","磁盘"],"dedup_key":"disk:/data","ttl_seconds":3600}'
# 恢复：用另一个 dedup_key（或同 key 再更新成「已恢复」），并给一个较短的 TTL
curl -sS -X POST "$UNOTIFY_URL/api/v1/notify" \
  -H "Authorization: Bearer $UNOTIFY_TOKEN" -H "Content-Type: application/json" \
  -d '{"title":"✅ 磁盘已恢复","body":"`/data` 使用率回落到 **71%**","format":"markdown",
       "priority":"default","tags":["告警","恢复"],"dedup_key":"disk:/data","ttl_seconds":600}'
```

```python
from unotify import UnotifyClient
client = UnotifyClient.from_env()

def alert(usage, recovered=False):
    return client.send(
        title="✅ 磁盘已恢复" if recovered else "⚠️ 磁盘告警",
        body=f"`/data` 使用率 **{usage}%**" + ("" if recovered else "（阈值 85%）"),
        format="markdown",
        priority="default" if recovered else "urgent",
        tags=["告警", "恢复" if recovered else "磁盘"],
        dedup_key="disk:/data",          # 同一个来源下唯一即可（≤64 字符）
        ttl_seconds=600 if recovered else 3600,
    )

print(alert(92)["updated"])   # False  -> 新建
print(alert(95)["updated"])   # True   -> 原地更新（seq 不变）
print(alert(71, recovered=True)["updated"])   # True -> 同一条更新为「已恢复」
```

CLI：

```bash
python sdk/python/unotify.py send --title "⚠️ 磁盘告警" --body "\`/data\` 使用率 **92%**" \
  --format markdown --priority urgent --dedup-key "disk:/data" --ttl 3600 --json
```

说明：`dedup_key` 只在**同一来源**内去重；命中时返回 HTTP 200 且 `updated:true`，`id/seq/created_at` 不变，内容与 `updated_at` 刷新、`read_at` 清空，App 侧收到 `message_update` 用同一个通知 ID 更新（不会堆一屏重复告警）。`ttl_seconds` 取 60–2592000，到期后消息被自动清理 —— 如果告警持续推送，TTL 会被不断续期；如果告警永不恢复，到期也会自动消失（App 侧由服务端清理后的 `message_delete` 同步）。恢复时如果想保留历史记录，建议用新 `dedup_key`（如 `disk:/data:recovered`）或把同一条更新为「已恢复」。

## 5. 示例脚本

```bash
bash sdk/examples/send.sh            # curl：Markdown + code + copy 动作
node sdk/examples/send.mjs           # Node 18+ 原生 fetch（也可 import { notify, sendCode }）
go run sdk/examples/send.go          # Go 标准库
```

## 6. 自测

```bash
python -m unittest discover -s sdk/python -p "test_*.py" -v
```

测试用 `http.server.ThreadingHTTPServer` 在随机端口起桩，覆盖：`send` 的 method/path/Authorization/Content-Type/JSON 体、`None` 字段省略与别名、`send_code` / `send_report_file` / `ping`、422/401/413/429 错误解析、非 JSON 错误体回退、连接拒绝的可读提示，以及 CLI 的 `send / ping / test`、`--body-file`（文件与 stdin）、互斥参数、`--copy` 解析、`--json`、环境变量与 `--url/--token` 优先级；v1.1 另覆盖 `format=image/auto`、`--remind-at / --remind-after-seconds / --remind-time` 的 payload 写入、互斥本地拦截、秒数范围与 `HH:MM` 格式校验、响应 `notify_at` 在普通与 `--json` 输出中可见；v1.3 另覆盖 `source_name` / `source_icon_svg` / `source_color` 仅提供时进入 payload，以及 CLI `--source-icon-svg-file` 正常读取与缺失文件报错退出（共 64 个用例）。
