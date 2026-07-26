// 상단 제목과 사용자 메뉴
import ProfileBar from './ProfileBar';

export default function AppHeader({ activeTool, activeToolLabel, utilityTools, user, onSelect, onLogout, onLogin }) {
  return <header className="topbar"><div><div className="eyebrow">AI 수업 도우미</div><h1>{activeTool === 'chat' ? '무엇이든 물어보세요' : activeToolLabel || '자료실'}</h1></div><ProfileBar utilityTools={utilityTools} activeTool={activeTool} onSelect={onSelect} user={user} onLogout={onLogout} onLogin={onLogin} /></header>;
}
