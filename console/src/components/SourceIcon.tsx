import { useEffect, useState } from 'react';
import type { CSSProperties } from 'react';

/** 兜底 emoji：服务端未返回图标时使用（v1.3 起由旧铃铛 🔔 改为 📣）。 */
export const DEFAULT_SOURCE_ICON = '📣';

interface SourceIconProps {
  /** 兜底 emoji（来源 icon 字段）；空值回退 DEFAULT_SOURCE_ICON */
  icon?: string | null;
  /** 可选 SVG 图标字符串（已通过服务端白名单校验）；非空时优先于 emoji 渲染 */
  iconSvg?: string | null;
  /** 来源颜色，用于 SVG 容器底色/边框；空值用中性浅灰 */
  color?: string | null;
  /** 容器边长（px），默认 18 */
  size?: number;
  /** emoji 是否放在圆角容器内（默认 false：纯 emoji 文本，用于 chips / 消息行内） */
  boxed?: boolean;
  className?: string;
}

function toSvgDataUri(iconSvg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(iconSvg)}`;
}

/** 来源图标：有合法 iconSvg 时渲染 data URI SVG（固定尺寸圆角容器），否则渲染 emoji；SVG 加载失败回退 emoji。 */
export default function SourceIcon({
  icon,
  iconSvg,
  color,
  size = 18,
  boxed = false,
  className,
}: SourceIconProps) {
  const [svgFailed, setSvgFailed] = useState(false);

  // 切换来源/消息时重置失败态，避免沿用上一条 SVG 的占位结果
  useEffect(() => {
    setSvgFailed(false);
  }, [iconSvg]);

  const svg = iconSvg !== null && iconSvg !== undefined && iconSvg.trim() !== '' ? iconSvg : null;
  const showSvg = svg !== null && !svgFailed;
  const emoji = icon !== null && icon !== undefined && icon.trim() !== '' ? icon : DEFAULT_SOURCE_ICON;

  const colorValue = color !== null && color !== undefined && color.trim() !== '' ? color : null;
  const radius = Math.max(6, Math.round(size * 0.3));
  const baseStyle: CSSProperties = {
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    flex: 'none',
    lineHeight: 1,
  };
  const classes = ['source-icon'];
  if (className) classes.push(className);

  if (showSvg) {
    const boxStyle: CSSProperties = {
      ...baseStyle,
      width: size,
      height: size,
      borderRadius: radius,
      border: '1px solid var(--border)',
      background: colorValue ?? 'var(--surface-2)',
    };
    return (
      <span className={`${classes.join(' ')} source-icon--svg`} style={boxStyle} aria-hidden="true">
        <img
          src={toSvgDataUri(svg)}
          alt=""
          draggable={false}
          onError={() => setSvgFailed(true)}
          style={{ width: Math.round(size * 0.72), height: Math.round(size * 0.72) }}
        />
      </span>
    );
  }

  if (boxed) {
    const boxStyle: CSSProperties = {
      ...baseStyle,
      width: size,
      height: size,
      borderRadius: radius,
      border: `1px solid ${colorValue ?? 'var(--border)'}`,
      background: 'var(--surface-2)',
      fontSize: Math.round(size * 0.55),
    };
    return (
      <span className={`${classes.join(' ')} source-icon--emoji-box`} style={boxStyle} aria-hidden="true">
        {emoji}
      </span>
    );
  }

  return (
    <span
      className={`${classes.join(' ')} source-icon--emoji`}
      style={{ ...baseStyle, fontSize: Math.round(size * 0.6) }}
      aria-hidden="true"
    >
      {emoji}
    </span>
  );
}
