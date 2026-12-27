interface HtmlPreviewProps {
  html: string;
}

/**
 * HTML 消息预览：<iframe sandbox="" srcDoc={html}>。
 * sandbox 为空字符串 = 最严格沙箱：禁止脚本、禁止同源访问、禁止表单/弹窗等（绝不添加 allow-scripts）。
 * 服务端入库前已用 nh3 白名单清洗 HTML，这里再加一层浏览器沙箱隔离。
 */
export default function HtmlPreview({ html }: HtmlPreviewProps) {
  if (html === '') {
    return <div className="empty-inline">（无 HTML 内容）</div>;
  }
  return (
    <div className="html-preview">
      <iframe
        className="html-preview-frame"
        sandbox=""
        srcDoc={html}
        title="HTML 内容"
        referrerPolicy="no-referrer"
      />
    </div>
  );
}
