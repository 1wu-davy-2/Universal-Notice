import { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { errorMessage } from '../api';
import { FORMAT_LABELS, formatDateTime, formatRemindLabel, isPending, priorityColor, priorityLabel } from '../format';
import type { Action, Message } from '../types';
import CopyButton from './CopyButton';
import HtmlPreview from './HtmlPreview';
import SourceIcon from './SourceIcon';

interface MessageDetailProps {
  message: Message;
  /** 重新标为未读（POST /messages/{id}/unread）；成功后父组件会更新 message.read_at */
  onMarkUnread: (id: string) => Promise<void>;
  /** 删除消息（DELETE /messages/{id}）；成功后父组件会把选中项切到下一条 */
  onDelete: (id: string) => Promise<void>;
  /** 窄屏下返回列表（宽屏由 CSS 隐藏） */
  onBack?: () => void;
}

/** 仅允许 http/https 链接，避免 javascript:/data: 等协议注入。 */
export function isHttpUrl(value: string | null | undefined): value is string {
  return typeof value === 'string' && /^https?:\/\//i.test(value.trim());
}

function ImageBody({ url }: { url: string }) {
  const [failed, setFailed] = useState(false);
  // 切换不同图片消息时重置失败态，避免沿用上一条的占位结果
  useEffect(() => {
    setFailed(false);
  }, [url]);
  if (!isHttpUrl(url)) {
    return <div className="empty-inline">图片链接无效</div>;
  }
  if (failed) {
    return <div className="empty-inline img-failed">图片加载失败</div>;
  }
  return (
    <div className="img-body">
      <img
        className="img-body-img"
        src={url}
        alt="消息图片"
        onError={() => setFailed(true)}
        referrerPolicy="no-referrer"
        loading="lazy"
      />
    </div>
  );
}

function renderBody(message: Message) {
  switch (message.format) {
    case 'image':
      return <ImageBody url={message.body} />;
    case 'markdown':
      return (
        <div className="md">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              a: ({ node: _node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" />,
            }}
          >
            {message.body}
          </ReactMarkdown>
        </div>
      );
    case 'html':
      return <HtmlPreview html={message.body} />;
    case 'code':
      return (
        <div className="code-wrap">
          <div className="code-head">
            <span className="code-label">代码</span>
            <CopyButton text={message.body} label="复制代码" copiedLabel="已复制" className="btn btn-sm" />
          </div>
          <pre className="code-block">
            <code>{message.body}</code>
          </pre>
        </div>
      );
    case 'text':
    default:
      return <div className="msg-text">{message.body !== '' ? message.body : '（无正文）'}</div>;
  }
}

export default function MessageDetail({ message, onMarkUnread, onDelete, onBack }: MessageDetailProps) {
  const [busyAction, setBusyAction] = useState<'unread' | 'delete' | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    setBusyAction(null);
    setActionError(null);
  }, [message.id]);

  const handleMarkUnread = async () => {
    if (busyAction !== null) return;
    setBusyAction('unread');
    setActionError(null);
    try {
      await onMarkUnread(message.id);
    } catch (err) {
      setActionError(`标为未读失败：${errorMessage(err)}`);
    } finally {
      setBusyAction(null);
    }
  };

  const handleDelete = async () => {
    if (busyAction !== null) return;
    const confirmed = window.confirm('确定删除这条消息吗？删除后无法恢复。');
    if (!confirmed) return;
    setBusyAction('delete');
    setActionError(null);
    try {
      await onDelete(message.id);
      // 成功后被删除或被切换，组件可能已卸载/换消息，不再更新本地状态
    } catch (err) {
      setActionError(`删除失败：${errorMessage(err)}`);
      setBusyAction(null);
    }
  };

  const renderAction = (action: Action, index: number) => {
    const key = `${index}-${action.type}-${action.label}`;
    if (action.type === 'copy') {
      return <CopyButton key={key} text={action.value} label={action.label} copiedLabel="已复制" className="btn btn-action" />;
    }
    if (isHttpUrl(action.value)) {
      return (
        <a key={key} className="btn btn-action" href={action.value} target="_blank" rel="noopener noreferrer">
          {action.label}
        </a>
      );
    }
    return (
      <button key={key} type="button" className="btn btn-action" disabled title="链接必须以 http:// 或 https:// 开头">
        {action.label}
      </button>
    );
  };

  const unread = message.read_at === null;
  const pending = isPending(message);

  return (
    <article className="detail" aria-label={message.title !== '' ? message.title : '(无标题)'}>
      {onBack !== undefined && (
        <button type="button" className="btn btn-ghost btn-sm back-btn" onClick={onBack}>
          ← 返回列表
        </button>
      )}

      <header className="detail-header">
        <div className="detail-top">
          <span className="chip chip-source">
            <SourceIcon
              icon={message.source.icon}
              iconSvg={message.source.icon_svg}
              color={message.source.color}
              size={14}
            />
            <span className="chip-dot" style={{ background: message.source.color }} aria-hidden="true" />
            <span>{message.source.name}</span>
          </span>
          <span className="detail-time">{formatDateTime(message.created_at)}</span>
          <span className="chip">{FORMAT_LABELS[message.format] ?? '其他'}</span>
          {pending && <span className="chip remind-badge">{formatRemindLabel(message.notify_at)}</span>}
          <span className="chip">
            <span className="chip-dot" style={{ background: priorityColor(message.priority) }} aria-hidden="true" />
            {priorityLabel(message.priority)}
          </span>
          {isHttpUrl(message.click_url) && (
            <a className="meta-link" href={message.click_url} target="_blank" rel="noopener noreferrer">
              相关链接 ↗
            </a>
          )}
        </div>
        <h1 className="detail-title">{message.title !== '' ? message.title : '(无标题)'}</h1>
        {message.tags.length > 0 && (
          <div className="tag-row">
            {message.tags.map((tag, index) => (
              <span className="tag-chip" key={`${index}-${tag}`}>
                #{tag}
              </span>
            ))}
          </div>
        )}
      </header>

      {message.actions.length > 0 && (
        <div className="detail-actions" aria-label="消息操作">
          {message.actions.map(renderAction)}
        </div>
      )}

      <div className="detail-body">{renderBody(message)}</div>

      {actionError !== null && (
        <div className="banner banner-error" role="alert">
          {actionError}
        </div>
      )}

      <footer className="detail-footer">
        <button
          type="button"
          className="btn"
          onClick={() => void handleMarkUnread()}
          disabled={busyAction !== null || unread}
          title={unread ? '当前已是未读状态' : '重新标为未读'}
        >
          {busyAction === 'unread' ? '处理中…' : '标为未读'}
        </button>
        <button type="button" className="btn btn-danger" onClick={() => void handleDelete()} disabled={busyAction !== null}>
          {busyAction === 'delete' ? '删除中…' : '删除'}
        </button>
        <span className="detail-readstate">
          {message.read_at !== null ? `已读于 ${formatDateTime(message.read_at)}` : '未读'}
        </span>
      </footer>
    </article>
  );
}
