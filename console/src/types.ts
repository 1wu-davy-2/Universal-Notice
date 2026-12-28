/**
 * 与 contracts/openapi.json 及 docs/02-架构与接口契约.md（§3）对齐的类型定义。
 * 所有时间字段均为 ISO-8601 UTC 字符串（带 Z）。
 */

export type MessageFormat = 'text' | 'markdown' | 'html' | 'code' | 'image' | 'auto';

export type PriorityName = 'min' | 'low' | 'default' | 'high' | 'urgent';

export interface User {
  id: number;
  username: string;
}

export interface LoginResponse {
  token: string;
  user: User;
}

export interface Me {
  id: number;
  username: string;
  server_version: string;
  ws_path: string;
}

export interface PairingCode {
  code: string;
  expires_at: string;
}

export interface Source {
  id: number;
  slug: string;
  name: string;
  icon: string;
  icon_svg?: string | null;
  color: string;
  default_priority: number;
  enabled: boolean;
  token_prefix: string;
  created_at: string;
}

export interface SourceList {
  items: Source[];
}

export interface SourceWithToken {
  source: Source;
  token: string;
}

export interface RotateTokenResponse {
  token: string;
  token_prefix: string;
}

export interface SourceCreateRequest {
  name: string;
  slug?: string;
  icon?: string;
  icon_svg?: string | null;
  color?: string;
  default_priority?: PriorityName | number;
}

export interface SourceUpdateRequest {
  name?: string;
  icon?: string;
  /** 省略 = 不改；传空串 "" 或 null = 清空服务端 icon_svg。 */
  icon_svg?: string | null;
  color?: string;
  default_priority?: PriorityName | number;
  enabled?: boolean;
}

/** 长期推送 API Key（控制台「API Key」页；明文仅在创建/轮换时返回一次）。 */
export interface ApiKey {
  id: number;
  name: string;
  key_prefix: string;
  created_at: string;
  last_used_at: string | null;
}

export interface ApiKeyList {
  items: ApiKey[];
}

export interface ApiKeyCreateRequest {
  name: string;
}

/** POST /api/v1/api-keys 与 .../rotate 的返回：api_key 元信息 + 一次性明文 key。 */
export interface ApiKeyWithKey {
  api_key: ApiKey;
  key: string;
}

export interface Action {
  type: 'copy' | 'open';
  label: string;
  value: string;
}

export interface MessageSource {
  id: number;
  slug: string;
  name: string;
  icon: string;
  icon_svg?: string | null;
  color: string;
}

export interface Message {
  id: string;
  seq: number;
  source: MessageSource;
  title: string;
  body: string;
  format: MessageFormat;
  priority: number;
  tags: string[];
  actions: Action[];
  click_url: string | null;
  code: string | null;
  created_at: string;
  updated_at: string;
  expires_at: string | null;
  read_at: string | null;
  /** 计划送达时间（UTC ISO8601 Z）；立即消息等于 created_at。旧后端缺字段时可能为 undefined。 */
  notify_at?: string;
  /** 实际送达时间（UTC ISO8601 Z）；null = 待提醒/定时；立即消息等于 created_at。旧后端缺字段时可能为 undefined。 */
  notified_at?: string | null;
}

export interface MessageList {
  items: Message[];
  has_more: boolean;
  latest_seq: number;
}

/** GET /api/v1/messages 查询参数（unread=1 表示仅未读；include_scheduled=1 连待提醒消息一并返回） */
export interface MessageQuery {
  limit?: number;
  before_seq?: number;
  after_seq?: number;
  source_id?: number;
  unread?: 1;
  q?: string;
  include_scheduled?: 1;
}

export interface QuietHours {
  enabled: boolean;
  start: string;
  end: string;
  timezone: string;
}

export interface SettingsResponse {
  quiet_hours: QuietHours;
}

export interface QuietHoursPatchBody {
  enabled?: boolean;
  start?: string;
  end?: string;
  timezone?: string;
}

export interface ReadState {
  id: string;
  read_at: string | null;
}

export interface ReadAllRequest {
  source_id?: number;
}

export interface ReadAllResponse {
  updated: number;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}
