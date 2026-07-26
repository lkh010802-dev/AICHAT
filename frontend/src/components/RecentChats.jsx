// 최근 채팅 목록
import { studyTools } from '../config/navigation';

export default function RecentChats({ chats, activeChatId, onOpen, onRename, onDelete }) {
  return (
    <section className="recent-section">
      <div className="section-label">최근 채팅</div>
      {chats.length === 0 && <div className="empty-chats">아직 채팅방이 없습니다.</div>}
      {chats.map((chat) => (
        <div className={`recent-chat-row ${activeChatId === chat.id ? 'is-selected' : ''}`} key={chat.id}>
          <button type="button" className="recent-chat" onClick={() => onOpen(chat)}>
            <span>{chat.title}</span>
            <small>{studyTools.includes(chat.kind) ? '학습(예습·복습·퀴즈)' : '일반 채팅'}</small>
          </button>
          <div className="chat-actions">
            <button type="button" onClick={() => onRename(chat)} aria-label="이름 변경">✎</button>
            <button type="button" onClick={() => onDelete(chat)} aria-label="삭제">×</button>
          </div>
        </div>
      ))}
    </section>
  );
}
