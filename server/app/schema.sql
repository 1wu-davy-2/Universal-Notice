-- Universal Notice schema (contract §2). Keep statements in sync with docs/02-架构与接口契约.md.

CREATE TABLE IF NOT EXISTS users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  username      TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,           -- pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>（标准库 hashlib.pbkdf2_hmac，20 万次）
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT NOT NULL UNIQUE,
  token_prefix TEXT NOT NULL,            -- 前 10 位，仅用于展示
  device_name  TEXT NOT NULL DEFAULT '',
  created_at   TEXT NOT NULL,
  last_seen_at TEXT,
  revoked_at   TEXT
);

CREATE TABLE IF NOT EXISTS sources (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  slug             TEXT NOT NULL UNIQUE, -- ^[a-z0-9][a-z0-9-]{0,31}$
  name             TEXT NOT NULL,
  icon             TEXT NOT NULL DEFAULT '📣',  -- emoji，≤ 8 字符
  icon_svg         TEXT,                  -- 可选安全 SVG 图标（v4，≤4096 字符）
  color            TEXT NOT NULL DEFAULT '#3B82F6', -- #RRGGBB
  default_priority INTEGER NOT NULL DEFAULT 3,
  enabled          INTEGER NOT NULL DEFAULT 1,
  token_hash       TEXT NOT NULL UNIQUE, -- sha256(token) hex
  token_prefix     TEXT NOT NULL,
  created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
  seq          INTEGER PRIMARY KEY AUTOINCREMENT,
  id           TEXT NOT NULL UNIQUE,      -- ULID
  source_id    INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  title        TEXT NOT NULL DEFAULT '',
  body         TEXT NOT NULL DEFAULT '',  -- html 已清洗后存储；image 为图片 URL
  format       TEXT NOT NULL DEFAULT 'text' CHECK(format IN ('text','markdown','html','code','image')),
  priority     INTEGER NOT NULL DEFAULT 3 CHECK(priority BETWEEN 1 AND 5),
  tags_json    TEXT NOT NULL DEFAULT '[]',
  actions_json TEXT NOT NULL DEFAULT '[]',
  click_url    TEXT,
  code         TEXT,                      -- 验证码/Key 原值（可选）
  dedup_key    TEXT,
  source_name       TEXT,                 -- v4：推送级展示名覆盖（不改 sources 表）
  source_icon_svg   TEXT,                 -- v4：推送级 SVG 图标覆盖
  source_color      TEXT,                 -- v4：推送级颜色覆盖
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  expires_at   TEXT,
  read_at      TEXT,
  notify_at    TEXT,                      -- 计划/实际到点时刻（UTC Z）；立即消息 = created_at
  notified_at  TEXT                       -- NULL = 待提醒；到点广播后置为 now（UTC Z）
);
CREATE INDEX IF NOT EXISTS idx_messages_source ON messages(source_id, seq DESC);
CREATE INDEX IF NOT EXISTS idx_messages_dedup ON messages(source_id, dedup_key);
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);

CREATE TABLE IF NOT EXISTS pairing_codes (
  code_hash  TEXT PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL,
  used_at    TEXT,
  attempts   INTEGER NOT NULL DEFAULT 0
);

-- v1.2.0: 长期推送 API Key（仅推送用，不可调 session 接口）。
CREATE TABLE IF NOT EXISTS api_keys (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  key_hash     TEXT NOT NULL UNIQUE,
  key_prefix   TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  last_used_at TEXT,
  revoked_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);

-- 用户级设置（v1.1 新增；当前为个人单用户部署，所有来源共享管理员设置行）。
CREATE TABLE IF NOT EXISTS user_settings (
  user_id       INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  quiet_enabled INTEGER NOT NULL DEFAULT 0,
  quiet_start   TEXT NOT NULL DEFAULT '23:00',
  quiet_end     TEXT NOT NULL DEFAULT '09:30',
  timezone      TEXT NOT NULL DEFAULT 'Asia/Shanghai',
  updated_at    TEXT NOT NULL
);
