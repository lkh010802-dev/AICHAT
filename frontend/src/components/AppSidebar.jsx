// 좌측 도구 메뉴와 최근 채팅 목록
import ToolNavigation from './ToolNavigation';
import RecentChats from './RecentChats';

export default function AppSidebar({ tools, utilityTools, activeTool, displayChats, activeChatId, onSelect, onCreateChat, onOpen, onRename, onDelete }) {
  return <aside className="sidebar"><div className="sidebar-scroll-area"><div className="brand"><span className="brand-mark">✦</span><span>스터디메이트</span></div><button type="button" className="new-chat-button" onClick={onCreateChat}>＋ 새 채팅</button><ToolNavigation tools={tools} utilityTools={utilityTools} activeTool={activeTool} onSelect={onSelect} /><div className="sidebar-divider" /><RecentChats chats={displayChats} activeChatId={activeChatId} onOpen={onOpen} onRename={onRename} onDelete={onDelete} /></div></aside>;
}
