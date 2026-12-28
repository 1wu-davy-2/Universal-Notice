import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, errorMessage } from '../api';
import TokenModal from '../components/TokenModal';
import { formatDateTime } from '../format';
import type { ApiKey } from '../types';

const NAME_MAX = 40;

interface SecretModalState {
  title: string;
  key: string;
  hint?: string;
  curlExample: string;
}

/** 用当前同源地址生成 curl 推送示例；`source` 为可选字段，示例中一并标注。 */
function buildCurlExample(key: string): string {
  const origin = window.location.origin;
  return [
    `curl -X POST ${origin}/api/v1/notify \\`,
    `  -H "Authorization: Bearer ${key}" \\`,
    `  -H "Content-Type: application/json" \\`,
    `  -d '{"title":"部署完成","body":"v1.2 已上线","source":"github"}'`,
  ].join('\n');
}

export default function ApiKeysPage() {
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState('');
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [rowBusy, setRowBusy] = useState<number | null>(null);
  const [secret, setSecret] = useState<SecretModalState | null>(null);

  const loadKeys = useCallback(async (showLoading: boolean) => {
    if (showLoading) setLoading(true);
    setError(null);
    try {
      const res = await api.listApiKeys();
      setKeys(res.items);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      if (showLoading) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadKeys(true);
  }, [loadKeys]);

  useEffect(() => {
    if (notice === null) return;
    const timer = window.setTimeout(() => setNotice(null), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const openCreate = () => {
    setName('');
    setCreateError(null);
    setShowCreate(true);
  };

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (creating) return;
    const trimmed = name.trim();
    if (trimmed === '') {
      setCreateError('请填写 Key 名称');
      return;
    }
    if (Array.from(trimmed).length > NAME_MAX) {
      setCreateError(`名称最长 ${NAME_MAX} 个字符`);
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const res = await api.createApiKey({ name: trimmed });
      setShowCreate(false);
      setName('');
      void loadKeys(false);
      setSecret({
        title: `API Key 已创建 · ${res.api_key.name}`,
        key: res.key,
        hint: '明文仅本次展示；也可用 X-API-Key: <key> 头代替 Authorization。source 为可选字段，不传时归入默认「API 推送」来源。',
        curlExample: buildCurlExample(res.key),
      });
    } catch (err) {
      setCreateError(errorMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const handleRotate = async (item: ApiKey) => {
    if (rowBusy !== null) return;
    const confirmed = window.confirm(
      `确定轮换「${item.name}」的 API Key 吗？\n\n旧 Key 将立即失效，使用旧 Key 的脚本/连接器需要更新为新 Key。`,
    );
    if (!confirmed) return;
    setRowBusy(item.id);
    setError(null);
    try {
      const res = await api.rotateApiKey(item.id);
      setKeys((prev) => prev.map((x) => (x.id === res.api_key.id ? res.api_key : x)));
      setSecret({
        title: `新 API Key · ${res.api_key.name}`,
        key: res.key,
        hint: '旧 Key 已立即失效，请把新 Key 更新到调用方。',
        curlExample: buildCurlExample(res.key),
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRowBusy(null);
    }
  };

  const handleDelete = async (item: ApiKey) => {
    if (rowBusy !== null) return;
    const confirmed = window.confirm(
      `确定删除 API Key「${item.name}」吗？\n\n删除后旧 Key 将无法再推送，且无法恢复。`,
    );
    if (!confirmed) return;
    setRowBusy(item.id);
    setError(null);
    try {
      await api.deleteApiKey(item.id);
      setKeys((prev) => prev.filter((x) => x.id !== item.id));
      setNotice(`已删除 API Key「${item.name}」`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRowBusy(null);
    }
  };

  return (
    <div className="api-keys-page">
      <div className="page-head">
        <div>
          <h1 className="page-title">API Key</h1>
          <p className="page-sub">
            长期推送凭证（<code className="mono">unk_</code> 开头），可在脚本、CI 或服务器上直接推送通知；不用于登录控制台。明文仅在创建或轮换时展示一次。
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={openCreate}>
          新建 API Key
        </button>
      </div>

      {error !== null && (
        <div className="banner banner-error" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-sm banner-action" onClick={() => void loadKeys(true)}>
            重试
          </button>
        </div>
      )}
      {notice !== null && (
        <div className="banner banner-success" role="status">
          {notice}
        </div>
      )}

      {showCreate && (
        <form className="card form-card" onSubmit={(event) => void handleCreate(event)} aria-label="新建 API Key" noValidate>
          <h2 className="form-card-title">新建 API Key</h2>
          <div className="form-grid">
            <label className="field">
              <span className="field-label">
                名称 <span className="req" aria-hidden="true">*</span>
              </span>
              <input
                className="input"
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={NAME_MAX}
                placeholder="例如：GitHub Actions"
                autoComplete="off"
                autoFocus
              />
              <span className="field-hint">1–40 个字符，便于在控制台识别用途</span>
            </label>
          </div>
          {createError !== null && (
            <div className="banner banner-error" role="alert">
              {createError}
            </div>
          )}
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? '创建中…' : '创建 API Key'}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                setShowCreate(false);
                setCreateError(null);
              }}
              disabled={creating}
            >
              取消
            </button>
          </div>
        </form>
      )}

      <div className="card table-card">
        {loading ? (
          <div className="pane-state">
            <p className="pane-state-text">加载中…</p>
          </div>
        ) : keys.length === 0 ? (
          <div className="pane-state">
            <p className="pane-state-title">还没有 API Key</p>
            <p className="pane-state-text">
              点击右上角「新建 API Key」创建第一个长期推送凭证；创建后会一次性展示明文 Key，请立即复制保存。
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">Key 前缀</th>
                  <th scope="col">创建时间</th>
                  <th scope="col">最近使用</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {keys.map((item) => {
                  return (
                    <tr key={item.id}>
                      <td>
                        <span className="source-name">{item.name}</span>
                      </td>
                      <td>
                        <code className="mono">{item.key_prefix}…</code>
                      </td>
                      <td className="nowrap">{formatDateTime(item.created_at)}</td>
                      <td className="nowrap">
                        {item.last_used_at === null ? (
                          <span className="text-3">从未使用</span>
                        ) : (
                          formatDateTime(item.last_used_at)
                        )}
                      </td>
                      <td>
                        <div className="table-actions">
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void handleRotate(item)}
                            disabled={rowBusy !== null}
                          >
                            轮换
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() => void handleDelete(item)}
                            disabled={rowBusy !== null}
                          >
                            删除
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {secret !== null && (
        <TokenModal
          title={secret.title}
          token={secret.key}
          hint={secret.hint}
          curlExample={secret.curlExample}
          copyLabel="复制 API Key"
          copiedLabel="已复制 API Key"
          onClose={() => setSecret(null)}
        />
      )}
    </div>
  );
}
