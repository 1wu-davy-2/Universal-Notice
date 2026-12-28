import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, api, errorMessage } from '../api';
import MessageDetail from '../components/MessageDetail';
import SourceIcon from '../components/SourceIcon';
import { formatRemindLabel, formatShortTime, isPending, previewText, priorityColor } from '../format';
import type { Message, MessageQuery, Source } from '../types';

const PAGE_LIMIT = 30;
const SEARCH_MAX_LENGTH = 64;
const PREVIEW_MAX_LENGTH = 180;
const AUTO_REFRESH_MS = 30000;

function itemPreview(message: Message): string {
  const text = previewText(message.body, message.format);
  if (text === '') {
    return message.code !== null && message.code !== '' ? `验证码：${message.code}` : '（无正文）';
  }
  return text.length > PREVIEW_MAX_LENGTH ? `${text.slice(0, PREVIEW_MAX_LENGTH)}…` : text;
}

function barColor(priority: number): string {
  return priority >= 4 ? priorityColor(priority) : 'var(--priority-bar)';
}

export default function InboxPage() {
  // 来源下拉
  const [sources, setSources] = useState<Source[]>([]);
  const [sourcesError, setSourcesError] = useState<string | null>(null);

  // 筛选条件
  const [sourceId, setSourceId] = useState<number | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [includeScheduled, setIncludeScheduled] = useState(false);
  const [searchInput, setSearchInput] = useState('');
  const [q, setQ] = useState('');

  // 列表
  const [messages, setMessages] = useState<Message[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);

  // 详情
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<Message | null>(null);

  // 顶部提示
  const [markingAll, setMarkingAll] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const listReqRef = useRef(0);
  const selectedIdRef = useRef<string | null>(null);
  const messagesRef = useRef<Message[]>([]);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    if (notice === null) return;
    const timer = window.setTimeout(() => setNotice(null), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  // 来源列表（用于下拉筛选；失败不影响收件箱主流程）
  useEffect(() => {
    let alive = true;
    api
      .listSources()
      .then((res) => {
        if (!alive) return;
        setSources(res.items);
        setSourcesError(null);
      })
      .catch((err: unknown) => {
        if (alive) setSourcesError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, []);

  const buildParams = useCallback(
    (extra?: { before_seq?: number; limit?: number }): MessageQuery => {
      const params: MessageQuery = { limit: extra?.limit ?? PAGE_LIMIT };
      if (sourceId !== null) params.source_id = sourceId;
      if (unreadOnly) params.unread = 1;
      if (includeScheduled) params.include_scheduled = 1;
      if (q !== '') params.q = q;
      if (extra?.before_seq !== undefined) params.before_seq = extra.before_seq;
      return params;
    },
    [sourceId, unreadOnly, includeScheduled, q],
  );

  const applyReadState = useCallback((id: string, readAt: string | null) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, read_at: readAt } : m)));
  }, []);

  /**
   * 拉取第一页。
   * - reset：筛选条件变化时使用，清空选中与详情；
   * - refresh：刷新按钮使用，保留当前选中项（若仍在第一页则同步其内容）。
   */
  const fetchFirstPage = useCallback(
    async (mode: 'reset' | 'refresh') => {
      const reqId = listReqRef.current + 1;
      listReqRef.current = reqId;
      setListLoading(true);
      setListError(null);
      setLoadMoreError(null);
      try {
        const page = await api.listMessages(buildParams());
        if (reqId !== listReqRef.current) return;
        setMessages(page.items);
        setHasMore(page.has_more);
        if (mode === 'reset') {
          selectedIdRef.current = null;
          setSelectedId(null);
          setDetail(null);
        } else {
          const selId = selectedIdRef.current;
          if (selId !== null) {
            const found = page.items.find((m) => m.id === selId);
            if (found !== undefined) {
              setDetail((prev) =>
                prev !== null && prev.id === found.id
                  ? { ...prev, ...found, read_at: found.read_at ?? prev.read_at ?? null }
                  : prev,
              );
            }
          }
        }
      } catch (err) {
        if (reqId !== listReqRef.current) return;
        setListError(errorMessage(err));
      } finally {
        if (reqId === listReqRef.current) setListLoading(false);
      }
    },
    [buildParams],
  );

  // 首次进入与筛选条件变化时重置列表
  useEffect(() => {
    void fetchFirstPage('reset');
  }, [fetchFirstPage]);

  // 30s 自动刷新（仅页面可见时）：把第一页新消息/更新合并到列表顶部
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      void api
        .listMessages(buildParams())
        .then((page) => {
          const prev = messagesRef.current;
          const prevById = new Map(prev.map((m) => [m.id, m]));
          const freshIds = new Set(page.items.map((m) => m.id));
          const head = page.items.map((m) => {
            const old = prevById.get(m.id);
            return old === undefined ? m : { ...m, read_at: m.read_at ?? old.read_at };
          });
          const older = prev.filter((m) => !freshIds.has(m.id));
          setMessages([...head, ...older]);
          // 仅当列表还停留在第一页时才更新 has_more，避免破坏已加载的分页
          if (prev.length <= page.items.length) {
            setHasMore(page.has_more);
          }
          const selId = selectedIdRef.current;
          if (selId !== null) {
            const found = page.items.find((m) => m.id === selId);
            if (found !== undefined) {
              setDetail((d) =>
                d !== null && d.id === found.id
                  ? { ...d, ...found, read_at: found.read_at ?? d.read_at ?? null }
                  : d,
              );
            }
          }
        })
        .catch(() => {
          // 自动刷新失败静默忽略，不打扰阅读
        });
    }, AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [buildParams]);

  const selectMessage = useCallback(
    async (msg: Message) => {
      selectedIdRef.current = msg.id;
      setSelectedId(msg.id);
      setDetail(msg);
      setActionError(null);

      const fetchFull = async () => {
        try {
          const full = await api.getMessage(msg.id);
          if (selectedIdRef.current !== msg.id) return;
          setDetail((prev) =>
            prev !== null && prev.id === full.id
              ? { ...prev, ...full, read_at: full.read_at ?? prev.read_at ?? null }
              : full,
          );
          setMessages((prev) =>
            prev.map((m) =>
              m.id === full.id ? { ...m, ...full, read_at: full.read_at ?? m.read_at } : m,
            ),
          );
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            if (selectedIdRef.current === msg.id) {
              selectedIdRef.current = null;
              setSelectedId(null);
              setDetail(null);
            }
            setMessages((prev) => prev.filter((m) => m.id !== msg.id));
            setNotice('该消息不存在或已被删除');
          }
          // 其它错误：列表数据已包含完整正文，继续使用即可
        }
      };

      const markReadIfNeeded = async () => {
        if (msg.read_at !== null) return;
        const optimistic = new Date().toISOString();
        applyReadState(msg.id, optimistic);
        setDetail((prev) => (prev !== null && prev.id === msg.id ? { ...prev, read_at: optimistic } : prev));
        try {
          const res = await api.markRead(msg.id);
          applyReadState(msg.id, res.read_at);
          setDetail((prev) => (prev !== null && prev.id === msg.id ? { ...prev, read_at: res.read_at } : prev));
        } catch (err) {
          applyReadState(msg.id, null);
          setDetail((prev) => (prev !== null && prev.id === msg.id ? { ...prev, read_at: null } : prev));
          if (selectedIdRef.current === msg.id) {
            setActionError(`标为已读失败：${errorMessage(err)}`);
          }
        }
      };

      await Promise.all([fetchFull(), markReadIfNeeded()]);
    },
    [applyReadState],
  );

  const handleMarkUnread = useCallback(
    async (id: string) => {
      const res = await api.markUnread(id);
      applyReadState(id, res.read_at);
      setDetail((prev) => (prev !== null && prev.id === id ? { ...prev, read_at: res.read_at } : prev));
    },
    [applyReadState],
  );

  const handleDelete = useCallback(
    async (id: string) => {
      await api.deleteMessage(id);
      const current = messagesRef.current;
      const index = current.findIndex((m) => m.id === id);
      const remaining = current.filter((m) => m.id !== id);
      setMessages(remaining);
      if (selectedIdRef.current === id) {
        const next = index >= 0 ? (remaining[index] ?? remaining[index - 1] ?? null) : null;
        if (next !== null) {
          void selectMessage(next);
        } else {
          selectedIdRef.current = null;
          setSelectedId(null);
          setDetail(null);
        }
      }
    },
    [selectMessage],
  );

  const handleReadAll = useCallback(async () => {
    if (markingAll) return;
    setMarkingAll(true);
    setActionError(null);
    try {
      const res = await api.readAll(sourceId ?? undefined);
      const nowIso = new Date().toISOString();
      setNotice(res.updated > 0 ? `已将 ${res.updated} 条消息标为已读` : '没有未读消息需要标记');
      setMessages((prev) => prev.map((m) => (m.read_at === null ? { ...m, read_at: nowIso } : m)));
      setDetail((prev) => (prev !== null && prev.read_at === null ? { ...prev, read_at: nowIso } : prev));
      if (unreadOnly) {
        await fetchFirstPage('refresh');
      }
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setMarkingAll(false);
    }
  }, [markingAll, sourceId, unreadOnly, fetchFirstPage]);

  const loadMore = useCallback(async () => {
    if (loadingMore) return;
    const last = messagesRef.current[messagesRef.current.length - 1];
    if (last === undefined) return;
    const reqId = listReqRef.current;
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const page = await api.listMessages(buildParams({ before_seq: last.seq }));
      if (reqId !== listReqRef.current) return;
      setMessages((prev) => {
        const seen = new Set(prev.map((m) => m.id));
        return [...prev, ...page.items.filter((m) => !seen.has(m.id))];
      });
      setHasMore(page.has_more);
    } catch (err) {
      if (reqId !== listReqRef.current) return;
      setLoadMoreError(errorMessage(err));
    } finally {
      setLoadingMore(false);
    }
  }, [loadingMore, buildParams]);

  const handleSearchSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const next = searchInput.trim().slice(0, SEARCH_MAX_LENGTH);
    if (next === q) {
      void fetchFirstPage('reset');
    } else {
      setSearchInput(next);
      setQ(next);
    }
  };

  const handleBack = useCallback(() => {
    selectedIdRef.current = null;
    setSelectedId(null);
    setDetail(null);
  }, []);

  const hasActiveFilter = sourceId !== null || unreadOnly || q !== '';

  return (
    <div className="inbox">
      <div className="card inbox-toolbar" role="search" aria-label="消息筛选与操作">
        <div className="toolbar-group">
          <button
            type="button"
            className="btn"
            onClick={() => void fetchFirstPage('refresh')}
            disabled={listLoading}
          >
            {listLoading ? '刷新中…' : '刷新'}
          </button>
          <select
            className="select toolbar-select"
            value={sourceId === null ? '' : String(sourceId)}
            onChange={(event) => setSourceId(event.target.value === '' ? null : Number(event.target.value))}
            aria-label="按来源筛选"
          >
            <option value="">全部来源</option>
            {sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.icon} {s.name}
              </option>
            ))}
          </select>
          <label className="checkbox-inline">
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(event) => setUnreadOnly(event.target.checked)}
            />
            <span>仅未读</span>
          </label>
          <label className="checkbox-inline">
            <input
              type="checkbox"
              checked={includeScheduled}
              onChange={(event) => setIncludeScheduled(event.target.checked)}
            />
            <span>显示定时提醒</span>
          </label>
        </div>
        <form className="search-form" onSubmit={handleSearchSubmit}>
          <input
            className="input"
            type="search"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            placeholder="搜索标题或正文"
            aria-label="搜索消息"
            maxLength={SEARCH_MAX_LENGTH}
          />
          <button type="submit" className="btn">
            搜索
          </button>
        </form>
        <button
          type="button"
          className="btn push-right"
          onClick={() => void handleReadAll()}
          disabled={markingAll || messages.length === 0}
        >
          {markingAll ? '标记中…' : '全部标为已读'}
        </button>
      </div>

      {sourcesError !== null && (
        <div className="banner banner-warn" role="status">
          来源列表加载失败：{sourcesError}（来源筛选可能不完整）
        </div>
      )}
      {notice !== null && (
        <div className="banner banner-success" role="status">
          {notice}
        </div>
      )}
      {actionError !== null && (
        <div className="banner banner-error" role="alert">
          {actionError}
        </div>
      )}

      <div className={`inbox-body${selectedId !== null ? ' has-selection' : ''}`}>
        <section className="card inbox-list-pane" aria-label="消息列表">
          {listError !== null ? (
            <div className="pane-state">
              <p className="pane-state-title">加载失败</p>
              <p className="pane-state-text">{listError}</p>
              <button type="button" className="btn" onClick={() => void fetchFirstPage('refresh')}>
                重试
              </button>
            </div>
          ) : listLoading && messages.length === 0 ? (
            <div className="pane-state">
              <p className="pane-state-text">加载中…</p>
            </div>
          ) : messages.length === 0 ? (
            <div className="pane-state">
              <p className="pane-state-title">暂无消息</p>
              <p className="pane-state-text">
                {hasActiveFilter
                  ? '没有符合当前筛选条件的消息，试试清除筛选条件。'
                  : '新消息到达后会出现在这里；可在「设置」中查看 curl 接入示例。'}
              </p>
            </div>
          ) : (
            <>
              <ul className="msg-list">
                {messages.map((m) => {
                  const unread = m.read_at === null;
                  const selected = m.id === selectedId;
                  const pending = isPending(m);
                  return (
                    <li key={m.id} className="msg-li">
                      <button
                        type="button"
                        className={`msg-item${selected ? ' selected' : ''}${unread ? ' unread' : ''}`}
                        onClick={() => void selectMessage(m)}
                        aria-current={selected ? 'true' : undefined}
                      >
                        <span className="msg-priority-bar" style={{ background: barColor(m.priority) }} aria-hidden="true" />
                        <span className="msg-item-main">
                          <span className="msg-item-top">
                            <span className="msg-source">
                              <SourceIcon
                                icon={m.source.icon}
                                iconSvg={m.source.icon_svg}
                                color={m.source.color}
                                size={16}
                              />
                              <span className="msg-source-name">{m.source.name}</span>
                            </span>
                            <span className="msg-time">{formatShortTime(m.created_at)}</span>
                          </span>
                          <span className="msg-title-row">
                            {unread && <span className="unread-dot" aria-hidden="true" />}
                            <span className="msg-title">{m.title !== '' ? m.title : '(无标题)'}</span>
                            {pending && <span className="remind-badge">{formatRemindLabel(m.notify_at)}</span>}
                            {unread && <span className="sr-only">未读</span>}
                          </span>
                          <span className="msg-preview">{itemPreview(m)}</span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              {loadMoreError !== null && (
                <div className="pane-state pane-state-inline">
                  <p className="pane-state-text">加载更多失败：{loadMoreError}</p>
                  <button type="button" className="btn btn-sm" onClick={() => void loadMore()}>
                    重试
                  </button>
                </div>
              )}
              {hasMore && (
                <div className="load-more">
                  <button type="button" className="btn" onClick={() => void loadMore()} disabled={loadingMore}>
                    {loadingMore ? '加载中…' : '加载更多'}
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        <section className="card inbox-detail-pane" aria-label="消息详情">
          {detail !== null ? (
            <MessageDetail message={detail} onMarkUnread={handleMarkUnread} onDelete={handleDelete} onBack={handleBack} />
          ) : (
            <div className="pane-state pane-state-tall">
              <p className="pane-state-title">未选择消息</p>
              <p className="pane-state-text">从左侧列表选择一条消息查看完整内容。</p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
