import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, errorMessage } from '../api';
import SourceIcon from '../components/SourceIcon';
import TokenModal from '../components/TokenModal';
import { PRIORITY_OPTIONS, formatDateTime, priorityColor, priorityLabel } from '../format';
import type { Source, SourceCreateRequest, SourceUpdateRequest } from '../types';

const DEFAULT_ICON = '📣';
const DEFAULT_COLOR = '#3B82F6';
const DEFAULT_PRIORITY = 3;
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,31}$/;
const NAME_MAX = 40;
const ICON_MAX = 8;
const ICON_SVG_MAX = 4096;

interface TokenModalState {
  title: string;
  token: string;
  hint?: string;
}

interface CreateFormState {
  name: string;
  slug: string;
  icon: string;
  iconSvg: string;
  color: string;
  priority: number;
}

interface EditFormState {
  name: string;
  icon: string;
  iconSvg: string;
  color: string;
  priority: number;
}

function emptyCreateForm(): CreateFormState {
  return { name: '', slug: '', icon: DEFAULT_ICON, iconSvg: '', color: DEFAULT_COLOR, priority: DEFAULT_PRIORITY };
}

/** 读取用户选择的 .svg 文件文本；失败时通过 onError 回调提示，不抛异常。 */
function readSvgFile(file: File | undefined, apply: (text: string) => void, onError: (message: string) => void): void {
  if (file === undefined || file === null) return;
  const reader = new FileReader();
  reader.onload = () => {
    const text = typeof reader.result === 'string' ? reader.result : '';
    apply(text);
  };
  reader.onerror = () => onError('读取 SVG 文件失败，请重试或直接粘贴 SVG 文本');
  reader.readAsText(file);
}

/** <input type="color"> 只接受 #rrggbb */
function normalizeColor(color: string): string {
  return /^#[0-9a-fA-F]{6}$/.test(color) ? color.toLowerCase() : DEFAULT_COLOR;
}

export default function SourcesPage() {
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [createForm, setCreateForm] = useState<CreateFormState>(emptyCreateForm);
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [editing, setEditing] = useState<Source | null>(null);
  const [editForm, setEditForm] = useState<EditFormState | null>(null);
  const [editError, setEditError] = useState<string | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);

  const [rowBusy, setRowBusy] = useState<number | null>(null);
  const [tokenModal, setTokenModal] = useState<TokenModalState | null>(null);

  const editNameRef = useRef<HTMLInputElement>(null);

  const loadSources = useCallback(async (showLoading: boolean) => {
    if (showLoading) setLoading(true);
    setError(null);
    try {
      const res = await api.listSources();
      setSources(res.items);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      if (showLoading) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSources(true);
  }, [loadSources]);

  useEffect(() => {
    if (notice === null) return;
    const timer = window.setTimeout(() => setNotice(null), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const closeEdit = useCallback(() => {
    setEditing(null);
    setEditForm(null);
    setEditError(null);
    setSavingEdit(false);
  }, []);

  const closeTokenModal = useCallback(() => setTokenModal(null), []);

  // 编辑弹窗：打开后聚焦名称输入框，Esc 关闭
  useEffect(() => {
    if (editing === null) return;
    editNameRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeEdit();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [editing, closeEdit]);

  const openCreate = () => {
    setCreateForm(emptyCreateForm());
    setCreateError(null);
    setShowCreate(true);
  };

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (creating) return;
    const name = createForm.name.trim();
    const slug = createForm.slug.trim();
    const icon = createForm.icon.trim();
    if (name === '') {
      setCreateError('请填写来源名称');
      return;
    }
    if (name.length > NAME_MAX) {
      setCreateError(`来源名称最长 ${NAME_MAX} 个字符`);
      return;
    }
    if (slug !== '' && !SLUG_RE.test(slug)) {
      setCreateError('slug 只能包含小写字母、数字和连字符，须以字母或数字开头，最长 32 位');
      return;
    }
    if (Array.from(icon).length > ICON_MAX) {
      setCreateError(`图标最多 ${ICON_MAX} 个字符`);
      return;
    }
    const svgText = createForm.iconSvg.trim();
    if (svgText.length > ICON_SVG_MAX) {
      setCreateError(`SVG 图标最长 ${ICON_SVG_MAX} 个字符`);
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const payload: SourceCreateRequest = {
        name,
        icon: icon === '' ? DEFAULT_ICON : icon,
        color: normalizeColor(createForm.color),
        default_priority: createForm.priority,
      };
      if (slug !== '') payload.slug = slug;
      if (svgText !== '') payload.icon_svg = svgText;
      const res = await api.createSource(payload);
      setShowCreate(false);
      setCreateForm(emptyCreateForm());
      void loadSources(false);
      setTokenModal({
        title: `来源已创建 · ${res.source.name}`,
        token: res.token,
        hint: `slug 为 ${res.source.slug}，可用于 /api/v1/notify（来源 Token）或 /api/v1/ntfy/${res.source.slug}（ntfy 兼容）。`,
      });
    } catch (err) {
      setCreateError(errorMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const openEdit = (source: Source) => {
    setEditing(source);
    setEditForm({
      name: source.name,
      icon: source.icon,
      iconSvg: source.icon_svg ?? '',
      color: normalizeColor(source.color),
      priority: source.default_priority,
    });
    setEditError(null);
  };

  const handleSaveEdit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (editing === null || editForm === null || savingEdit) return;
    const name = editForm.name.trim();
    const icon = editForm.icon.trim();
    if (name === '') {
      setEditError('请填写来源名称');
      return;
    }
    if (name.length > NAME_MAX) {
      setEditError(`来源名称最长 ${NAME_MAX} 个字符`);
      return;
    }
    if (Array.from(icon).length > ICON_MAX) {
      setEditError(`图标最多 ${ICON_MAX} 个字符`);
      return;
    }
    const svgText = editForm.iconSvg.trim();
    if (svgText.length > ICON_SVG_MAX) {
      setEditError(`SVG 图标最长 ${ICON_SVG_MAX} 个字符`);
      return;
    }
    setSavingEdit(true);
    setEditError(null);
    try {
      const updateBody: SourceUpdateRequest = {
        name,
        icon: icon === '' ? DEFAULT_ICON : icon,
        color: normalizeColor(editForm.color),
        default_priority: editForm.priority,
      };
      // 未改动 → 省略该字段；清空文本域 → 传空串清空服务端 icon_svg；新 SVG → 传文本
      const originalSvg = (editing.icon_svg ?? '').trim();
      if (svgText !== originalSvg) {
        updateBody.icon_svg = svgText;
      }
      const updated = await api.updateSource(editing.id, updateBody);
      setSources((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      closeEdit();
      setNotice(`已保存「${updated.name}」`);
    } catch (err) {
      setEditError(errorMessage(err));
      setSavingEdit(false);
    }
  };

  const handleToggle = async (source: Source) => {
    if (rowBusy !== null) return;
    setRowBusy(source.id);
    setError(null);
    try {
      const updated = await api.updateSource(source.id, { enabled: !source.enabled });
      setSources((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      setNotice(
        updated.enabled
          ? `已启用「${updated.name}」`
          : `已停用「${updated.name}」，使用其 Token 的推送将返回 403`,
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRowBusy(null);
    }
  };

  const handleRotate = async (source: Source) => {
    if (rowBusy !== null) return;
    const confirmed = window.confirm(
      `确定轮换「${source.name}」的 Token 吗？\n\n旧 Token 将立即失效，使用旧 Token 的脚本/连接器需要更新为新 Token。`,
    );
    if (!confirmed) return;
    setRowBusy(source.id);
    setError(null);
    try {
      const res = await api.rotateSourceToken(source.id);
      setSources((prev) => prev.map((s) => (s.id === source.id ? { ...s, token_prefix: res.token_prefix } : s)));
      setTokenModal({
        title: `新 Token · ${source.name}`,
        token: res.token,
        hint: '旧 Token 已立即失效，请把新 Token 更新到调用方。',
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRowBusy(null);
    }
  };

  const handleDelete = async (source: Source) => {
    if (rowBusy !== null) return;
    const confirmed = window.confirm(
      `确定删除来源「${source.name}」吗？\n\n该来源下的所有消息会被一并删除，且无法恢复。`,
    );
    if (!confirmed) return;
    setRowBusy(source.id);
    setError(null);
    try {
      await api.deleteSource(source.id);
      setSources((prev) => prev.filter((s) => s.id !== source.id));
      setNotice(`已删除来源「${source.name}」及其消息`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRowBusy(null);
    }
  };

  return (
    <div className="sources-page">
      <div className="page-head">
        <div>
          <h1 className="page-title">来源</h1>
          <p className="page-sub">
            每个来源拥有独立 Token，是不同服务/脚本的推送入口；停用后其推送返回 403，删除会级联删除该来源的全部消息。
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={openCreate}>
          新建来源
        </button>
      </div>

      {error !== null && (
        <div className="banner banner-error" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-sm banner-action" onClick={() => void loadSources(true)}>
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
        <form className="card form-card" onSubmit={(event) => void handleCreate(event)} aria-label="新建来源" noValidate>
          <h2 className="form-card-title">新建来源</h2>
          <div className="form-grid">
            <label className="field">
              <span className="field-label">
                名称 <span className="req" aria-hidden="true">*</span>
              </span>
              <input
                className="input"
                value={createForm.name}
                onChange={(event) => setCreateForm({ ...createForm, name: event.target.value })}
                maxLength={NAME_MAX}
                placeholder="例如：邮箱验证码"
                autoComplete="off"
              />
            </label>
            <label className="field">
              <span className="field-label">slug（可选）</span>
              <input
                className="input"
                value={createForm.slug}
                onChange={(event) => setCreateForm({ ...createForm, slug: event.target.value })}
                maxLength={32}
                placeholder="留空自动生成，例如 mail"
                autoComplete="off"
                spellCheck={false}
              />
              <span className="field-hint">仅小写字母、数字、连字符 [a-z0-9-]；也作为 ntfy 地址 /api/v1/ntfy/&lt;slug&gt;</span>
            </label>
            <label className="field">
              <span className="field-label">图标（emoji）</span>
              <input
                className="input input-emoji"
                value={createForm.icon}
                onChange={(event) => setCreateForm({ ...createForm, icon: event.target.value })}
                maxLength={ICON_MAX}
                placeholder={DEFAULT_ICON}
                autoComplete="off"
              />
              <span className="field-hint">最多 8 个字符，默认 {DEFAULT_ICON}</span>
            </label>
            <label className="field">
              <span className="field-label">颜色</span>
              <span className="color-field">
                <input
                  type="color"
                  className="color-input"
                  value={normalizeColor(createForm.color)}
                  onChange={(event) => setCreateForm({ ...createForm, color: event.target.value })}
                  aria-label="来源颜色"
                />
                <code className="color-value">{normalizeColor(createForm.color)}</code>
              </span>
              <span className="field-hint">用于 Android 通知的小图标着色</span>
            </label>
            <label className="field">
              <span className="field-label">默认优先级</span>
              <select
                className="select"
                value={String(createForm.priority)}
                onChange={(event) => setCreateForm({ ...createForm, priority: Number(event.target.value) })}
              >
                {PRIORITY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <span className="field-hint">推送未指定 priority 时使用</span>
            </label>
          </div>
          <label className="field field-svg">
            <span className="field-label">SVG 图标（可选，优先于 emoji）</span>
            <textarea
              className="input textarea-svg"
              rows={4}
              value={createForm.iconSvg}
              onChange={(event) => setCreateForm({ ...createForm, iconSvg: event.target.value })}
              placeholder={'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">…</svg>'}
              spellCheck={false}
            />
            <span className="svg-field-actions">
              <label className="btn btn-sm svg-file-btn">
                选择 .svg 文件
                <input
                  type="file"
                  accept=".svg,image/svg+xml"
                  hidden
                  onChange={(event) => {
                    readSvgFile(
                      event.target.files?.[0],
                      (text) => setCreateForm((prev) => ({ ...prev, iconSvg: text })),
                      (message) => setCreateError(message),
                    );
                    event.target.value = '';
                  }}
                />
              </label>
              <button
                type="button"
                className="btn btn-sm"
                disabled={createForm.iconSvg === ''}
                onClick={() => setCreateForm((prev) => ({ ...prev, iconSvg: '' }))}
              >
                清除
              </button>
              <span className="svg-preview">
                <SourceIcon icon={createForm.icon} iconSvg={createForm.iconSvg} color={createForm.color} size={36} boxed />
              </span>
            </span>
            <span className="field-hint">粘贴 SVG 源码或选择本地 .svg 文件（≤{ICON_SVG_MAX} 字符）；留空则不设置 SVG 图标，展示上方 emoji。</span>
          </label>
          {createError !== null && (
            <div className="banner banner-error" role="alert">
              {createError}
            </div>
          )}
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? '创建中…' : '创建来源'}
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
        ) : sources.length === 0 ? (
          <div className="pane-state">
            <p className="pane-state-title">还没有来源</p>
            <p className="pane-state-text">
              点击右上角「新建来源」创建第一个推送入口；创建后会一次性展示明文 Token，请立即复制保存。
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">来源</th>
                  <th scope="col">slug</th>
                  <th scope="col">默认优先级</th>
                  <th scope="col">状态</th>
                  <th scope="col">Token 前缀</th>
                  <th scope="col">创建时间</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {sources.map((source) => {
                  const busy = rowBusy === source.id;
                  return (
                    <tr key={source.id}>
                      <td>
                        <div className="source-cell">
                          <SourceIcon
                            icon={source.icon}
                            iconSvg={source.icon_svg}
                            color={source.color}
                            size={30}
                            boxed
                          />
                          <span className="source-name">{source.name}</span>
                        </div>
                      </td>
                      <td>
                        <code className="mono">{source.slug}</code>
                      </td>
                      <td>
                        <span className="prio-chip">
                          <span
                            className="chip-dot"
                            style={{ background: priorityColor(source.default_priority) }}
                            aria-hidden="true"
                          />
                          {priorityLabel(source.default_priority)}
                        </span>
                      </td>
                      <td>
                        <span className={`badge ${source.enabled ? 'badge-on' : 'badge-off'}`}>
                          {source.enabled ? '启用中' : '已停用'}
                        </span>
                      </td>
                      <td>
                        <code className="mono">{source.token_prefix}…</code>
                      </td>
                      <td className="nowrap">{formatDateTime(source.created_at)}</td>
                      <td>
                        <div className="table-actions">
                          <button type="button" className="btn btn-sm" onClick={() => openEdit(source)} disabled={busy}>
                            编辑
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void handleToggle(source)}
                            disabled={rowBusy !== null}
                          >
                            {source.enabled ? '停用' : '启用'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void handleRotate(source)}
                            disabled={rowBusy !== null}
                          >
                            轮换 Token
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() => void handleDelete(source)}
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

      {editing !== null && editForm !== null && (
        <div
          className="modal-overlay"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !savingEdit) closeEdit();
          }}
        >
          <div className="modal" role="dialog" aria-modal="true" aria-labelledby="edit-source-title">
            <h2 className="modal-title" id="edit-source-title">
              编辑来源 · {editing.name}
            </h2>
            <p className="modal-hint">
              slug 创建后不可修改，当前为 <code className="mono">{editing.slug}</code>。
            </p>
            <form className="form-stack" onSubmit={(event) => void handleSaveEdit(event)} noValidate>
              <label className="field">
                <span className="field-label">
                  名称 <span className="req" aria-hidden="true">*</span>
                </span>
                <input
                  ref={editNameRef}
                  className="input"
                  value={editForm.name}
                  onChange={(event) => setEditForm({ ...editForm, name: event.target.value })}
                  maxLength={NAME_MAX}
                  autoComplete="off"
                />
              </label>
              <div className="form-grid">
                <label className="field">
                  <span className="field-label">图标（emoji）</span>
                  <input
                    className="input input-emoji"
                    value={editForm.icon}
                    onChange={(event) => setEditForm({ ...editForm, icon: event.target.value })}
                    maxLength={ICON_MAX}
                    autoComplete="off"
                  />
                </label>
                <label className="field">
                  <span className="field-label">颜色</span>
                  <span className="color-field">
                    <input
                      type="color"
                      className="color-input"
                      value={editForm.color}
                      onChange={(event) => setEditForm({ ...editForm, color: event.target.value })}
                      aria-label="来源颜色"
                    />
                    <code className="color-value">{editForm.color}</code>
                  </span>
                </label>
              </div>
              <label className="field">
                <span className="field-label">默认优先级</span>
                <select
                  className="select"
                  value={String(editForm.priority)}
                  onChange={(event) => setEditForm({ ...editForm, priority: Number(event.target.value) })}
                >
                  {PRIORITY_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field field-svg">
                <span className="field-label">SVG 图标（可选，优先于 emoji）</span>
                <textarea
                  className="input textarea-svg"
                  rows={4}
                  value={editForm.iconSvg}
                  onChange={(event) => setEditForm({ ...editForm, iconSvg: event.target.value })}
                  placeholder={'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">…</svg>'}
                  spellCheck={false}
                />
                <span className="svg-field-actions">
                  <label className="btn btn-sm svg-file-btn">
                    选择 .svg 文件
                    <input
                      type="file"
                      accept=".svg,image/svg+xml"
                      hidden
                      onChange={(event) => {
                        readSvgFile(
                          event.target.files?.[0],
                          (text) => setEditForm((prev) => (prev === null ? prev : { ...prev, iconSvg: text })),
                          (message) => setEditError(message),
                        );
                        event.target.value = '';
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={editForm.iconSvg === ''}
                    onClick={() => setEditForm((prev) => (prev === null ? prev : { ...prev, iconSvg: '' }))}
                  >
                    清除
                  </button>
                  <span className="svg-preview">
                    <SourceIcon icon={editForm.icon} iconSvg={editForm.iconSvg} color={editForm.color} size={36} boxed />
                  </span>
                </span>
                <span className="field-hint">
                  ≤{ICON_SVG_MAX} 字符；不修改则保持原值，清空后保存将移除该来源的 SVG 图标。
                </span>
              </label>
              {editError !== null && (
                <div className="banner banner-error" role="alert">
                  {editError}
                </div>
              )}
              <div className="modal-actions">
                <button type="button" className="btn" onClick={closeEdit} disabled={savingEdit}>
                  取消
                </button>
                <button type="submit" className="btn btn-primary" disabled={savingEdit}>
                  {savingEdit ? '保存中…' : '保存'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {tokenModal !== null && (
        <TokenModal title={tokenModal.title} token={tokenModal.token} hint={tokenModal.hint} onClose={closeTokenModal} />
      )}
    </div>
  );
}
