import { useEffect, useRef } from 'react';
import CopyButton from './CopyButton';

interface TokenModalProps {
  title: string;
  /** 明文 Token / API Key（仅此一次由服务端返回） */
  token: string;
  /** 可选补充说明 */
  hint?: string;
  /** 可选 curl 示例（等宽代码块展示，附独立复制按钮） */
  curlExample?: string;
  /** 明文复制按钮文案，默认「复制 Token」 */
  copyLabel?: string;
  /** 复制成功后的文案，默认「已复制 Token」 */
  copiedLabel?: string;
  onClose: () => void;
}

/** 一次性明文 Token 弹窗：Esc 或点击遮罩关闭，支持一键复制（带降级方案）。 */
export default function TokenModal({
  title,
  token,
  hint,
  curlExample,
  copyLabel = '复制 Token',
  copiedLabel = '已复制 Token',
  onClose,
}: TokenModalProps) {
  const tokenRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    tokenRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  return (
    <div
      className="modal-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="token-modal-title">
        <h2 className="modal-title" id="token-modal-title">
          {title}
        </h2>
        <p className="modal-warning">只显示这一次，请立即复制保存。</p>
        {hint !== undefined && <p className="modal-hint">{hint}</p>}
        <div className="token-box" ref={tokenRef} tabIndex={0} aria-label="明文 Token">
          {token}
        </div>
        {curlExample !== undefined && (
          <div className="curl-block">
            <pre className="curl-code">{curlExample}</pre>
            <div className="curl-actions">
              <CopyButton text={curlExample} label="复制 curl" copiedLabel="已复制 curl" className="btn btn-sm" />
            </div>
          </div>
        )}
        <div className="modal-actions">
          <CopyButton text={token} label={copyLabel} copiedLabel={copiedLabel} className="btn btn-primary" />
          <button type="button" className="btn" onClick={onClose}>
            我已保存，关闭
          </button>
        </div>
      </div>
    </div>
  );
}
