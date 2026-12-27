#!/usr/bin/env node
// 万能通知 Universal Notice · Node.js 18+ 示例（原生 fetch，无需 npm install）
// 用法：
//   set UNOTIFY_URL=https://notice.example.com
//   set UNOTIFY_TOKEN=uns_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
//   node sdk/examples/send.mjs
//
// 也可以被其它脚本 import：`import { notify, sendCode } from "./send.mjs"`

const BASE_URL = (process.env.UNOTIFY_URL || "").replace(/\/+$/, "");
const TOKEN = process.env.UNOTIFY_TOKEN || "";

/**
 * 推送一条通知。
 * @param {object} fields 与 POST /api/v1/notify 请求体一致：
 *   title, body, format, priority, tags, code, actions, click_url, dedup_key, ttl_seconds
 * @returns {Promise<{id: string, seq: number, created_at: string, updated_at: string, updated: boolean}>}
 */
export async function notify(fields) {
  if (!BASE_URL) throw new Error("缺少环境变量 UNOTIFY_URL");
  if (!TOKEN) throw new Error("缺少环境变量 UNOTIFY_TOKEN");
  const res = await fetch(`${BASE_URL}/api/v1/notify`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${TOKEN}`,
      "Content-Type": "application/json; charset=utf-8",
      Accept: "application/json",
    },
    body: JSON.stringify(fields),
    signal: AbortSignal.timeout(15000),
  });
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const err = data && data.error ? data.error : { code: "http_error", message: text };
    const e = new Error(`[HTTP ${res.status} ${err.code}] ${err.message}`);
    e.status = res.status;
    e.code = err.code;
    e.details = err.details;
    throw e;
  }
  return data;
}

/** 推送一条验证码通知（Markdown + high + 复制按钮 + 10 分钟过期）。 */
export async function sendCode(code, { title = "验证码", sourceHint = "" } = {}) {
  const lines = [];
  if (sourceHint) lines.push(`来源：${sourceHint}`);
  lines.push(`您的验证码是 **${code}**，10 分钟内有效。`);
  return notify({
    title,
    body: lines.join("\n\n"),
    format: "markdown",
    priority: "high",
    tags: ["验证码"],
    code: String(code),
    actions: [{ type: "copy", label: "复制验证码", value: String(code) }],
    ttl_seconds: 600,
  });
}

import { fileURLToPath } from "node:url";
import path from "node:path";

const isMain =
  process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));

if (isMain) {
  // 直接运行本文件时：发一条演示通知
  const res = await sendCode("482913", { title: "GitHub 验证码", sourceHint: "GitHub" });
  console.log(res.updated ? `已原地更新 seq=${res.seq}` : `已推送 seq=${res.seq} id=${res.id}`);
}
