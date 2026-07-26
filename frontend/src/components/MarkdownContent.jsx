// 마크다운·코드 표시
function inlineParts(text, keyPrefix) {
  // 인라인 강조 처리
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={`${keyPrefix}-strong-${index}`}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={`${keyPrefix}-code-${index}`}>{part.slice(1, -1)}</code>;
    }
    return <span key={`${keyPrefix}-text-${index}`}>{part}</span>;
  });
}

export default function MarkdownContent({ content }) {
  // 줄 단위 렌더링
  const lines = String(content || '').split(/\r?\n/);
  const blocks = [];
  let codeLines = [];
  let inCode = false;

  const flushCode = () => {
    // 코드 블록 출력
    if (!inCode) return;
    blocks.push(<pre className="markdown-code" key={`code-${blocks.length}`}><code>{codeLines.join('\n')}</code></pre>);
    codeLines = [];
    inCode = false;
  };

  lines.forEach((line, index) => {
    if (line.trim().startsWith('```')) {
      if (inCode) flushCode();
      else inCode = true;
      return;
    }
    if (inCode) {
      codeLines.push(line);
      return;
    }
    if (!line.trim()) return;
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const Tag = `h${heading[1].length}`;
      blocks.push(<Tag key={`heading-${index}`}>{inlineParts(heading[2], `heading-${index}`)}</Tag>);
      return;
    }
    if (/^[-*]\s+/.test(line)) {
      blocks.push(<li key={`item-${index}`}>{inlineParts(line.replace(/^[-*]\s+/, ''), `item-${index}`)}</li>);
      return;
    }
    if (/^\d+\.\s+/.test(line)) {
      blocks.push(<li className="markdown-numbered-item" key={`number-${index}`}>{inlineParts(line.replace(/^\d+\.\s+/, ''), `number-${index}`)}</li>);
      return;
    }
    blocks.push(<p key={`paragraph-${index}`}>{inlineParts(line, `paragraph-${index}`)}</p>);
  });
  flushCode();
  return <div className="markdown-content">{blocks}</div>;
}
