import { useEffect, useRef, useState } from 'react';

type CopyState = 'idle' | 'copied' | 'failed';

interface CopyButtonProps {
  /** 要复制的纯文本 */
  text: string;
  /** 默认按钮文案，默认「复制」 */
  label?: string;
  /** 复制成功后的文案，默认「已复制」 */
  copiedLabel?: string;
  className?: string;
  disabled?: boolean;
  title?: string;
}

function legacyCopy(text: string): boolean {
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.setAttribute('readonly', '');
  ta.style.position = 'fixed';
  ta.style.top = '0';
  ta.style.left = '-9999px';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, ta.value.length);
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  document.body.removeChild(ta);
  if (previousFocus !== null) previousFocus.focus();
  return ok;
}

/** 优先 navigator.clipboard，失败（或非安全上下文）时回退 textarea + execCommand。 */
async function copyText(text: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard !== undefined && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // 权限被拒等情况，继续走降级方案
    }
  }
  return legacyCopy(text);
}

export default function CopyButton({
  text,
  label = '复制',
  copiedLabel = '已复制',
  className = 'btn',
  disabled = false,
  title,
}: CopyButtonProps) {
  const [state, setState] = useState<CopyState>('idle');
  const timerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleClick = async () => {
    if (disabled) return;
    const ok = await copyText(text);
    if (!mountedRef.current) return;
    setState(ok ? 'copied' : 'failed');
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      if (mountedRef.current) setState('idle');
    }, 1800);
  };

  const textLabel = state === 'copied' ? copiedLabel : state === 'failed' ? '复制失败' : label;
  const stateClass = state === 'copied' ? ' is-copied' : state === 'failed' ? ' is-failed' : '';

  return (
    <button
      type="button"
      className={`${className}${stateClass}`}
      onClick={() => void handleClick()}
      disabled={disabled}
      title={title}
    >
      {textLabel}
    </button>
  );
}
