import type {
  ApiKeyCreateRequest,
  ApiKeyList,
  ApiKeyWithKey,
  LoginResponse,
  Me,
  Message,
  MessageList,
  MessageQuery,
  PairingCode,
  ReadAllResponse,
  ReadState,
  RotateTokenResponse,
  SettingsResponse,
  QuietHoursPatchBody,
  Source,
  SourceCreateRequest,
  SourceList,
  SourceUpdateRequest,
  SourceWithToken,
} from './types';

/** 控制台由服务端同源托管，API 基址为空字符串（开发环境由 Vite 代理 /api）。 */
export const API_BASE = '';
export const TOKEN_KEY = 'unotify_token';

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // 隐私模式等场景下 localStorage 不可写：忽略，本次会话仍可在内存中使用
  }
}

export function clearToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    // 忽略
  }
}

/** 统一错误对象：从 {error:{code,message,details}} 解析而来。status=0 表示网络层失败。 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown> | undefined;

  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function isApiError(err: unknown): err is ApiError {
  return err instanceof ApiError;
}

/** 把任意 catch 到的值转成可展示的中文/服务端消息。 */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message !== '') return err.message;
  return '发生未知错误，请稍后重试';
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function defaultHttpMessage(status: number): string {
  switch (status) {
    case 400:
      return '请求参数有误';
    case 401:
      return '未登录或登录已失效';
    case 403:
      return '没有权限执行该操作';
    case 404:
      return '资源不存在';
    case 409:
      return '资源冲突';
    case 410:
      return '资源已过期';
    case 413:
      return '内容过大';
    case 422:
      return '参数校验失败';
    case 429:
      return '请求过于频繁，请稍后再试';
    default:
      return status >= 500 ? '服务端内部错误，请稍后重试' : `请求失败（HTTP ${status}）`;
  }
}

interface ParsedError {
  code: string;
  message: string;
  details: Record<string, unknown> | undefined;
}

function parseErrorBody(data: unknown, status: number): ParsedError {
  if (isRecord(data) && isRecord(data.error)) {
    const code = typeof data.error.code === 'string' ? data.error.code : 'http_error';
    const message =
      typeof data.error.message === 'string' && data.error.message !== ''
        ? data.error.message
        : defaultHttpMessage(status);
    const details = isRecord(data.error.details) ? data.error.details : undefined;
    return { code, message, details };
  }
  return { code: 'http_error', message: defaultHttpMessage(status), details: undefined };
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  body?: unknown;
  /** 是否附带 Authorization 头，默认 true；登录接口传 false */
  auth?: boolean;
  /** 401 时是否按全局约定清 token 并跳转 /login，默认 true */
  handleUnauthorized?: boolean;
}

function handleUnauthorized(): void {
  clearToken();
  if (window.location.pathname !== '/login') {
    window.location.replace('/login');
  }
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET';
  const headers: Record<string, string> = { Accept: 'application/json' };

  if (options.auth !== false) {
    const token = getToken();
    if (token !== null && token !== '') {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  let body: string | undefined;
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { method, headers, body });
  } catch {
    throw new ApiError(0, 'network_error', '无法连接服务器，请检查网络或服务是否正常运行');
  }

  if (res.status === 204) {
    return undefined as unknown as T;
  }

  let text = '';
  try {
    text = await res.text();
  } catch {
    text = '';
  }

  let data: unknown = null;
  if (text !== '') {
    try {
      data = JSON.parse(text) as unknown;
    } catch {
      data = null;
    }
  }

  if (!res.ok) {
    const parsed = parseErrorBody(data, res.status);
    if (res.status === 401 && options.auth !== false && options.handleUnauthorized !== false) {
      handleUnauthorized();
    }
    throw new ApiError(res.status, parsed.code, parsed.message, parsed.details);
  }

  return data as T;
}

function buildMessageQuery(params: MessageQuery): string {
  const search = new URLSearchParams();
  if (params.limit !== undefined) search.set('limit', String(params.limit));
  if (params.before_seq !== undefined) search.set('before_seq', String(params.before_seq));
  if (params.after_seq !== undefined) search.set('after_seq', String(params.after_seq));
  if (params.source_id !== undefined) search.set('source_id', String(params.source_id));
  if (params.unread !== undefined) search.set('unread', String(params.unread));
  if (params.include_scheduled !== undefined) search.set('include_scheduled', String(params.include_scheduled));
  if (params.q !== undefined && params.q !== '') search.set('q', params.q);
  const qs = search.toString();
  return qs === '' ? '' : `?${qs}`;
}

export const api = {
  // ---- 认证 ----
  login(username: string, password: string): Promise<LoginResponse> {
    return request<LoginResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: { username, password },
      auth: false,
    });
  },

  me(): Promise<Me> {
    return request<Me>('/api/v1/auth/me');
  },

  logout(): Promise<void> {
    return request<void>('/api/v1/auth/logout', { method: 'POST' });
  },

  changePassword(old_password: string, new_password: string): Promise<void> {
    return request<void>('/api/v1/auth/password', {
      method: 'POST',
      body: { old_password, new_password },
    });
  },

  createPairingCode(): Promise<PairingCode> {
    return request<PairingCode>('/api/v1/auth/pairing-code', { method: 'POST' });
  },

  // ---- 设置（免打扰时段） ----
  getSettings(): Promise<SettingsResponse> {
    return request<SettingsResponse>('/api/v1/settings');
  },

  patchSettings(body: { quiet_hours: QuietHoursPatchBody }): Promise<SettingsResponse> {
    return request<SettingsResponse>('/api/v1/settings', { method: 'PATCH', body });
  },

  // ---- 来源 ----
  listSources(): Promise<SourceList> {
    return request<SourceList>('/api/v1/sources');
  },

  createSource(payload: SourceCreateRequest): Promise<SourceWithToken> {
    return request<SourceWithToken>('/api/v1/sources', { method: 'POST', body: payload });
  },

  updateSource(id: number, payload: SourceUpdateRequest): Promise<Source> {
    return request<Source>(`/api/v1/sources/${encodeURIComponent(String(id))}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  deleteSource(id: number): Promise<void> {
    return request<void>(`/api/v1/sources/${encodeURIComponent(String(id))}`, { method: 'DELETE' });
  },

  rotateSourceToken(id: number): Promise<RotateTokenResponse> {
    return request<RotateTokenResponse>(
      `/api/v1/sources/${encodeURIComponent(String(id))}/rotate-token`,
      { method: 'POST' },
    );
  },

  // ---- API Key（长期推送凭证） ----
  listApiKeys(): Promise<ApiKeyList> {
    return request<ApiKeyList>('/api/v1/api-keys');
  },

  createApiKey(payload: ApiKeyCreateRequest): Promise<ApiKeyWithKey> {
    return request<ApiKeyWithKey>('/api/v1/api-keys', { method: 'POST', body: payload });
  },

  rotateApiKey(id: number): Promise<ApiKeyWithKey> {
    return request<ApiKeyWithKey>(`/api/v1/api-keys/${encodeURIComponent(String(id))}/rotate`, {
      method: 'POST',
    });
  },

  deleteApiKey(id: number): Promise<void> {
    return request<void>(`/api/v1/api-keys/${encodeURIComponent(String(id))}`, { method: 'DELETE' });
  },

  // ---- 消息 ----
  listMessages(params: MessageQuery): Promise<MessageList> {
    return request<MessageList>(`/api/v1/messages${buildMessageQuery(params)}`);
  },

  getMessage(id: string): Promise<Message> {
    return request<Message>(`/api/v1/messages/${encodeURIComponent(id)}`);
  },

  markRead(id: string): Promise<ReadState> {
    return request<ReadState>(`/api/v1/messages/${encodeURIComponent(id)}/read`, { method: 'POST' });
  },

  markUnread(id: string): Promise<ReadState> {
    return request<ReadState>(`/api/v1/messages/${encodeURIComponent(id)}/unread`, {
      method: 'POST',
    });
  },

  readAll(sourceId?: number): Promise<ReadAllResponse> {
    const body = sourceId === undefined ? {} : { source_id: sourceId };
    return request<ReadAllResponse>('/api/v1/messages/read-all', { method: 'POST', body });
  },

  deleteMessage(id: string): Promise<void> {
    return request<void>(`/api/v1/messages/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },
};
