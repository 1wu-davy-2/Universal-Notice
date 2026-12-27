import type { Message, MessageFormat, PriorityName } from './types';

export interface PriorityOption {
  value: number;
  name: PriorityName;
  label: string;
}

/** 与契约的优先级映射保持一致：min=1 / low=2 / default=3 / high=4 / urgent=5 */
export const PRIORITY_OPTIONS: readonly PriorityOption[] = [
  { value: 1, name: 'min', label: 'min · 最低' },
  { value: 2, name: 'low', label: 'low · 低' },
  { value: 3, name: 'default', label: 'default · 默认' },
  { value: 4, name: 'high', label: 'high · 高' },
  { value: 5, name: 'urgent', label: 'urgent · 紧急' },
];

export const FORMAT_LABELS: Record<MessageFormat, string> = {
  text: '纯文本',
  markdown: 'Markdown',
  html: 'HTML',
  code: '代码',
  image: '图片',
  auto: '自动',
};

export function priorityLabel(priority: number): string {
  switch (priority) {
    case 5:
      return '紧急 (5)';
    case 4:
      return '高 (4)';
    case 3:
      return '默认 (3)';
    case 2:
      return '低 (2)';
    case 1:
      return '最低 (1)';
    default:
      return `优先级 ${priority}`;
  }
}

/** 优先级语义色（返回 CSS 变量表达式，可直接用于 inline style）。 */
export function priorityColor(priority: number): string {
  if (priority >= 5) return 'var(--danger)';
  if (priority === 4) return 'var(--warning)';
  if (priority === 3) return 'var(--primary)';
  return 'var(--text-3)';
}

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

function parseDate(iso: string): Date | null {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** 列表时间：本地时区 MM-DD HH:mm */
export function formatShortTime(iso: string): string {
  const d = parseDate(iso);
  if (d === null) return iso;
  return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/** 详情时间：本地时区 YYYY-MM-DD HH:mm:ss */
export function formatDateTime(iso: string): string {
  const d = parseDate(iso);
  if (d === null) return iso;
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

const NAMED_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
  ensp: ' ',
  emsp: ' ',
  thinsp: ' ',
  hellip: '…',
  mdash: '—',
  ndash: '–',
  middot: '·',
  bull: '•',
  ldquo: '“',
  rdquo: '”',
  lsquo: '‘',
  rsquo: '’',
  copy: '©',
  reg: '®',
  trade: '™',
  times: '×',
  divide: '÷',
  yen: '¥',
  euro: '€',
  pound: '£',
};

/** 解码常见 HTML 实体（纯函数，用于生成摘要）。 */
function decodeEntities(input: string): string {
  return input.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z][a-zA-Z0-9]*);/g, (match, body: string) => {
    if (body.startsWith('#x') || body.startsWith('#X')) {
      const code = Number.parseInt(body.slice(2), 16);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
    }
    if (body.startsWith('#')) {
      const code = Number.parseInt(body.slice(1), 10);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
    }
    const named = NAMED_ENTITIES[body.toLowerCase()];
    return named !== undefined ? named : match;
  });
}

function collapseWhitespace(input: string): string {
  return input.replace(/\s+/g, ' ').trim();
}

function stripHtml(html: string): string {
  const cleaned = html
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<(script|style|noscript|template|head|title)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, ' ')
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(
      /<\/(p|div|li|tr|h[1-6]|blockquote|pre|table|ul|ol|section|article|header|footer|td|th)\s*>/gi,
      ' ',
    )
    .replace(/<[^>]*>/g, ' ');
  return decodeEntities(cleaned);
}

function stripMarkdown(md: string): string {
  let s = md;
  s = s.replace(/```[^\n`]*\n?([\s\S]*?)```/g, ' $1 ');
  s = s.replace(/~~~[^\n~]*\n?([\s\S]*?)~~~/g, ' $1 ');
  s = s.replace(/!\[([^\]]*)\]\([^)]*\)/g, ' $1 ');
  s = s.replace(/\[([^\]]*)\]\([^)]*\)/g, ' $1 ');
  s = s.replace(/<((?:https?|mailto):[^>\s]+)>/gi, '$1');
  s = s.replace(/`([^`\n]*)`/g, '$1');
  s = s.replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, '');
  s = s.replace(/^[ \t]{0,3}>[ \t]?/gm, '');
  s = s.replace(/^[ \t]{0,3}(?:[-*+]|\d{1,3}[.)])[ \t]+/gm, '');
  s = s.replace(/^[ \t]*([-*_])(?:[ \t]*\1){2,}[ \t]*$/gm, ' ');
  s = s.replace(/^[ \t]*\|?[ \t]*:?-{1,}:?[ \t]*(?:\|[ \t]*:?-{1,}:?[ \t]*)*\|?[ \t]*$/gm, (line) =>
    line.includes('-') ? ' ' : line,
  );
  s = s.replace(/\|/g, ' ');
  s = s.replace(/(\*\*|__)(?=\S)([\s\S]*?\S)\1/g, '$2');
  s = s.replace(/(\*|_)(?=\S)([\s\S]*?\S)\1/g, '$2');
  s = s.replace(/~~(?=\S)([\s\S]*?\S)~~/g, '$1');
  s = s.replace(/<[^>]*>/g, ' ');
  return decodeEntities(s);
}

/**
 * 纯函数：把任意格式的正文压成单行摘要文本。
 * - html：去标签 / 去 script、style / 解码实体
 * - markdown：去掉常见标记符号（标题、列表、引用、链接、强调、表格、围栏代码）
 * - text / code：保留原文，仅折叠空白
 */
/** 图片消息摘要：固定以「[图片]」开头，后附截断后的图片 URL / 主机名。 */
function imageSummary(body: string): string {
  const raw = collapseWhitespace(body);
  if (raw === '') return '[图片]';
  let host = raw;
  try {
    const u = new URL(raw);
    host = u.host;
  } catch {
    // 非合法 URL：直接保留原始文本
  }
  const max = 90;
  const url = raw.length > max ? `${raw.slice(0, max)}…` : raw;
  return host !== raw ? `[图片] ${host} 图片` : `[图片] ${url}`;
}

export function previewText(body: string, format: MessageFormat): string {
  if (body === '') return '';
  let text: string;
  switch (format) {
    case 'image':
      return imageSummary(body);
    case 'html':
      text = stripHtml(body);
      break;
    case 'markdown':
      text = stripMarkdown(body);
      break;
    case 'code':
    case 'text':
    default:
      text = body;
      break;
  }
  return collapseWhitespace(text);
}

/**
 * 判断是否为待提醒（定时）消息：`notified_at` 为 null 且 `notify_at` 有值。
 * 旧后端缺字段时 `notified_at === undefined` 按已到点处理，不误判为定时。
 */
export function isPending(message: Message): boolean {
  return message.notified_at === null && typeof message.notify_at === 'string' && message.notify_at !== '';
}

/** 本地时区 HH:MM；非法时间返回空串。 */
function formatLocalHM(d: Date): string {
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/**
 * 待提醒标记文案：同一天显示 `⏰ HH:MM 提醒`，跨天显示 `⏰ MM-DD HH:MM 提醒`。
 * 入参为 UTC ISO8601 Z 字符串，转为本地时区。
 */
export function formatRemindLabel(notifyAt: string | undefined | null): string {
  if (typeof notifyAt !== 'string' || notifyAt === '') return '';
  const d = parseDate(notifyAt);
  if (d === null) return '';
  const now = new Date();
  const sameDay =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate();
  if (sameDay) return `⏰ ${formatLocalHM(d)} 提醒`;
  return `⏰ ${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${formatLocalHM(d)} 提醒`;
}
