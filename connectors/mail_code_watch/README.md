# 邮箱验证码连接器（`connectors/mail_code_watch/`）

后台轮询一个 IMAP 邮箱（**只读**），发现新邮件就用正则提取验证码，通过 `POST /api/v1/notify` 推到「万能通知」，手机锁屏直接弹出验证码 + 「复制验证码」按钮。

```
connectors/mail_code_watch/
├── mail_watch.py          # 单文件，纯标准库（imaplib / email / sqlite3 / ssl / re / argparse / time）
├── config.example.env     # 配置模板
├── tests/test_extract.py  # 57 个 unittest（验证码提取 / 邮件解析 / payload / UID 追踪）
└── README.md
```

## 1. 它做了什么

1. `IMAP4_SSL(host, port, ssl_context=ssl.create_default_context())` → `login` → `select(mailbox, readonly=True)`。
   **只读选择**：之后 `FETCH` 不会把邮件标成已读，你在手机/网页邮箱上的未读状态不受影响。
2. 用 **UID 游标**追踪而不是依赖 `\Unseen`：
   - **首次运行**：`UID SEARCH ALL` 取当前最大 UID 记到状态库，**不回推历史邮件**；
   - 之后每轮 `UID SEARCH UID <last_uid+1>:*`（默认还会并上 `UNSEEN` 的未读邮件，见 `SEARCH_UNSEEN`），按 UID 升序 `UID FETCH (RFC822)`；
   - 每成功处理一封就推进 `last_uid`（SQLite `state(key,value)`），重启不重推。
3. 解析邮件：`email.message_from_bytes` → 解码主题/发件人（RFC 2047，UTF-8/GBK 都支持）→ 正文 multipart 递归，优先 `text/plain`，其次 `text/html` 去标签 + `html.unescape`；charset 解码失败用 `utf-8` + `errors=replace`。
4. 先对**主题**、再对**正文**做 `extract_code()`：
   - 关键词邻近优先：`验证码|校验码|动态码|确认码|verification code|verify code|code|otp|passcode`（英文还允许 `is/are/was`、如 `Your passcode is 4829`）+ 0~8 个非字母数字字符 + 4~8 位数字或含数字的字母数字（如 `A1B2C3`）；
   - 兜底：全文含「验证码 / code / otp」等关键词时，取第一个独立的 6 位数字；
   - 排除：`YYYYMMDD` 8 位日期、被更长数字/字母包裹的串（手机号、长订单号）、`postcode`/`decode` 这类英文单词里的 `code`。
5. 命中验证码 → 推送：标题 `📧 邮箱验证码 · <发件人>`，`format=markdown`、`priority=high`、`code`、`tags=["邮箱","验证码"]`、`dedup_key="mail:<Message-ID>"`、`ttl_seconds=900`；正文含发件人、主题、验证码代码块、原文摘要（≤600 字）。
   未命中且 `PUSH_NO_CODE=1` → 推一条摘要（`priority=default`，无 `code`/动作，`ttl_seconds=3600`）。
6. 断线处理：IMAP 异常 → 关闭、等 5 秒、重连；推送失败保持游标不动，下一轮重试；`SIGINT` 优雅退出。

## 2. 配置（环境变量，模板见 `config.example.env`）

| 变量 | 默认 | 说明 |
|---|---|---|
| `IMAP_HOST` | —（必填） | 如 `imap.qq.com` / `imap.163.com` / `imap.gmail.com` |
| `IMAP_PORT` | `993` | IMAP SSL 端口 |
| `IMAP_USER` | —（必填） | 邮箱账号 |
| `IMAP_PASS` | —（必填） | **授权码 / 应用专用密码**，不是登录密码（见 §4） |
| `IMAP_MAILBOX` | `INBOX` | 监听的文件夹 |
| `UNOTIFY_URL` | —（必填） | 如 `https://notice.example.com` |
| `UNOTIFY_TOKEN` | —（必填） | 来源 Token（`uns_` 开头，控制台「来源」页创建，只显示一次） |
| `POLL_SECONDS` | `15` | 轮询间隔（秒） |
| `STATE_PATH` | `./mail_watch_state.db` | 状态库（SQLite）路径 |
| `PUSH_NO_CODE` | `0` | `1`=所有新邮件都推摘要；`0`=只推含验证码的邮件 |
| `SEARCH_UNSEEN` | `1` | `1`=除 UID 区间外，额外把 `\Unseen` 邮件并入候选（防漏信）；`0`=只按 UID |
| `VERBOSE` | `0` | `1`=调试日志（等价 `--verbose`） |

## 3. 运行

```bash
# 1) 配置
cp connectors/mail_code_watch/config.example.env /etc/unotify-mailwatch.env
chmod 600 /etc/unotify-mailwatch.env
vi /etc/unotify-mailwatch.env            # 填 IMAP_HOST / IMAP_USER / IMAP_PASS（授权码）/ UNOTIFY_URL / UNOTIFY_TOKEN

# 2) 试跑一轮：只打印将要推送的 JSON，不推送、不写状态（首次运行会提示「当前最新 UID=xx，正式运行后只处理更新的邮件」）
set -a && . /etc/unotify-mailwatch.env && set +a
python connectors/mail_code_watch/mail_watch.py --once --dry-run --verbose

# 3) 正式跑一轮（调试）
python connectors/mail_code_watch/mail_watch.py --once

# 4) 常驻
python connectors/mail_code_watch/mail_watch.py
```

命令行参数只有三个：`--once`（跑一轮就退出）、`--dry-run`（只打印不推送、不改状态库）、`--verbose`（调试日志）。
退出码：`0` 正常；`1` IMAP/网络/推送错误；`2` 配置缺失（会告诉你缺哪个变量，不会甩堆栈）。

### systemd 常驻示例

`/etc/systemd/system/unotify-mailwatch.service`：

```ini
[Unit]
Description=Universal Notice mail code watcher (IMAP -> unotify)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=unotify
Group=unotify
WorkingDirectory=/opt/unotify
EnvironmentFile=/etc/unotify-mailwatch.env
Environment=STATE_PATH=/var/lib/unotify-mailwatch/state.db
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/unotify/connectors/mail_code_watch/mail_watch.py
Restart=always
RestartSec=5
StateDirectory=unotify-mailwatch
StateDirectoryMode=0750
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
```

```bash
sudo useradd --system --home /opt/unotify --shell /usr/sbin/nologin unotify
sudo mkdir -p /opt/unotify && sudo cp -r connectors /opt/unotify/   # 只拷贝连接器目录即可（纯标准库，无需 venv）
sudo systemctl daemon-reload && sudo systemctl enable --now unotify-mailwatch
journalctl -u unotify-mailwatch -f
```

> systemd 的 `EnvironmentFile` 不支持行内注释和引号，值里不要带 `#`；`STATE_PATH` 放 `/var/lib/...` 用 `StateDirectory` 自动创建并归属 `unotify`。

## 4. 各邮箱的密码/授权码（关键）

| 邮箱 | IMAP 服务器 | `IMAP_PASS` 用什么 | 开启位置（关键词） |
|---|---|---|---|
| **QQ 邮箱** | `imap.qq.com` | **授权码**（16 位），不是 QQ 密码 / 登录密码 | 网页版 设置 → 账号 → POP3/IMAP/SMTP 服务 → 开启 IMAP → 「生成授权码」 |
| **163 邮箱** | `imap.163.com` | **授权码**（客户端授权密码），不是登录密码 | 设置 → POP3/SMTP/IMAP → 开启 IMAP 服务 → 「新增授权码」 |
| **Gmail** | `imap.gmail.com` | **应用专用密码**（16 位），需先开启两步验证 | Google 账号 → 安全性 → 两步验证 → 应用专用密码 |
| Outlook / Office 365 | `outlook.office365.com` | 应用密码（若组织开启了两步验证） | Microsoft 账号 → 安全 → 高级安全选项 → 应用密码 |

- QQ/163 用登录密码会直接 `LOGIN failed`；用授权码才是对的。
- 163 对第三方客户端有"客户端授权"要求：如果第一次连接被拒（`Select failed` / `Unsafe Login`），先在网页版完成授权/安全设置，再重试。
- Gmail 在「安全性较低的应用」关闭后必须用应用专用密码。
- 连接器只读：不会标已读、不会删除、不会移动邮件；`STATE_PATH` 仅在本地。

## 5. 测试

```bash
python -m unittest discover -s connectors/mail_code_watch/tests -p "test_*.py" -v
```

覆盖 57 个用例：中文/英文/HTML/`&nbsp;`/GBK 编码/验证码只在主题/订单号与金额干扰/8 位日期排除/超长数字排除/`postcode` 单词排除等 `extract_code` 场景；multipart 优先纯文本、附件忽略、头部解码；`build_payload` 的标题/优先级/动作/dedup/TTL/摘要截断；`poll_once` 的首次运行不回推、只推新邮件、重复 Message-ID 跳过、推送失败不推进游标、dry-run 不改状态、`PUSH_NO_CODE`、`SEARCH_UNSEEN` 开关（用 `FakeIMAP` 桩模拟真实 `uid("search"/"fetch")` 调用形态）。

## 6. 常见问题

- **首次运行没收到任何历史验证码**：这是设计行为（只记录最新 UID，不回推）。想验证链路：给自己发一封测试邮件到邮箱，或在控制台/命令行用 `unotify.py test` 测试推送。
- **一直收不到**：加 `--verbose` 看是否 `UID SEARCH` 有候选、`extract_code` 是否命中；检查 `PUSH_NO_CODE`；看 `journalctl` 里的 HTTP 401/403/429（Token 被轮换/来源被停用/触发限流）。
- **重复收到同一条**：正常不会——`dedup_key="mail:<Message-ID>"` 让服务端原地更新；`STATE_PATH` 里的 `last_uid` 防止重复拉取。若手动删了状态库，会重新从「当前最新 UID」开始。
- **换了邮箱文件夹**：改 `IMAP_MAILBOX`，同时删掉状态库里旧的 `last_uid`（或换个 `STATE_PATH`），否则 UID 命名空间不同会错位。
- **QQ/163 用一段时间后登录失败**：授权码被重置/过期，重新生成并更新 `/etc/unotify-mailwatch.env`。
