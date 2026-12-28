/** 品牌母版标识（v1.3 新 N 字标）：橙圆角方 + 白 N 描边 + 右上白点，几何取自 brand/app-icon.svg。 */
interface BrandMarkProps {
  size?: number;
}

export default function BrandMark({ size = 28 }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 108 108" width={size} height={size} role="img" aria-label="万能通知" aria-hidden="true">
      <rect x="2" y="2" width="104" height="104" rx="25" fill="#FF6900" />
      <path
        d="M39 76 V34 L69 74 V32"
        fill="none"
        stroke="#FFFFFF"
        strokeWidth="12"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="82" cy="27" r="7" fill="#FFFFFF" />
    </svg>
  );
}
