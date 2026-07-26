// 채팅 메시지 목록과 최신 질문 이동 UI
import MessageBubble from './MessageBubble';
import ContextualChatEmpty from './ContextualChatEmpty';

export default function ChatPanel({ messages, panelRef, onScroll, activeTool, busy, copiedId, speakingId, onCopy, onSpeak, showLatest, onJumpLatest }) {
  const contextual = ['preview', 'quiz'].includes(activeTool);
  return <section ref={panelRef} onScroll={onScroll} className="chat-panel" aria-label={contextual ? '관련 질문 채팅' : '채팅 영역'} aria-busy={busy}>
    {busy && <div className="response-skeleton" aria-label="답변 준비 중"><span /><span /><span /></div>}
    {messages.length === 0 && contextual && <ContextualChatEmpty tool={activeTool} />}
    {messages.map((item, index) => <MessageBubble key={`${item.role}-${index}`} item={item} index={index} busy={busy} copiedId={copiedId} speakingId={speakingId} onCopy={onCopy} onSpeak={onSpeak} />)}
    {showLatest && <button type="button" className="jump-latest-button" onClick={onJumpLatest}>최신 질문으로 이동 ↓</button>}
  </section>;
}
