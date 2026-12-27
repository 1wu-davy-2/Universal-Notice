#!/usr/bin/env bash
# 万能通知 Universal Notice · curl 最小示例
# 用法：
#   export UNOTIFY_URL="https://notice.example.com"
#   export UNOTIFY_TOKEN="uns_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
#   bash sdk/examples/send.sh
#
# 发一条「GitHub 验证码」：Markdown 正文 + code + 自定义「复制」动作 + 点击链接。
set -euo pipefail

: "${UNOTIFY_URL:?请先设置环境变量 UNOTIFY_URL，例如 https://notice.example.com}"
: "${UNOTIFY_TOKEN:?请先设置环境变量 UNOTIFY_TOKEN（控制台创建来源时只显示一次的 uns_ 开头的 Token）}"

URL="${UNOTIFY_URL%/}/api/v1/notify"

# 用 heredoc 写 JSON 可以避免 shell 转义地狱；生产脚本里建议改用 python unotify.py 或 jq 生成 JSON
read -r -d '' PAYLOAD <<'JSON' || true
{
  "title": "GitHub 验证码",
  "body": "您的验证码是 **482913**，10 分钟内有效。\n\n> 若不是本人操作请忽略。",
  "format": "markdown",
  "priority": "high",
  "tags": ["验证码", "github"],
  "code": "482913",
  "actions": [
    {"type": "copy", "label": "复制验证码", "value": "482913"}
  ],
  "click_url": "https://github.com/login",
  "dedup_key": "github-login-code",
  "ttl_seconds": 600
}
JSON

echo "POST ${URL}"
curl -sS --fail-with-body -X POST "${URL}" \
  -H "Authorization: Bearer ${UNOTIFY_TOKEN}" \
  -H "Content-Type: application/json; charset=utf-8" \
  -d "${PAYLOAD}"
echo
