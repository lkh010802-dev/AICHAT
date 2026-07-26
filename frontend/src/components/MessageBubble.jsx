// 사용자·AI 메시지 본문과 부가 동작을 표시하는 컴포넌트
import MarkdownContent from './MarkdownContent';

export default function MessageBubble({ item, index, busy, copiedId, speakingId, onCopy, onSpeak }) {
  const messageId = item.id || `assistant-${index}`;
  return (
    <div className={`message-row ${item.role === 'user' ? 'user-row' : 'assistant-row'}`}>
      {item.role === 'assistant' && <div className="assistant-badge">✦</div>}
      <div className={`message-bubble ${item.role === 'user' ? 'user-bubble' : 'assistant-bubble'}`}>
        <div className="message-meta">{item.role === 'assistant' ? '스터디메이트' : '나'} <span>{index === 0 ? '지금' : ''}</span></div>
        {item.content ? <MarkdownContent content={item.content} /> : busy && item.role === 'assistant' ? <p className="typing-indicator" aria-label="답변 생성 중"><span />답변을 준비하고 있습니다...</p> : null}
        {item.sources?.length > 0 && <div className="sources-list"><strong>참고 출처</strong>{item.sources.map((source, sourceIndex) => <span key={`${source.filename}-${sourceIndex}`}>▧ {source.filename}{source.page ? ` · ${source.page}페이지` : ''}</span>)}</div>}
        {item.role === 'assistant' && item.content && <div className="message-actions"><button type="button" onClick={() => onCopy(item.content, messageId)}>{copiedId === messageId ? '복사됨' : '복사'}</button><button type="button" onClick={() => onSpeak(item.content, messageId)}>{speakingId === messageId ? '중지' : '🔊 듣기'}</button></div>}
        {index === 0 && item.role === 'assistant' && <div className="suggestion-box"><strong>추천 시작</strong><span>수업자료를 첨부하거나 궁금한 내용을 질문해 보세요.</span></div>}
      </div>
    </div>
  );
}
