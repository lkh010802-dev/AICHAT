// 사이드바 메뉴
export default function ToolNavigation({ tools, utilityTools, activeTool, onSelect }) {
  const primaryTools = tools.filter((tool) => !utilityTools.some((utility) => utility.id === tool.id));
  return (
    <nav className="primary-nav" aria-label="주요 메뉴">
      <button type="button" className={`nav-item ${activeTool === 'chat' ? 'is-active' : ''}`} onClick={() => onSelect('chat')}><span>▣</span> 채팅</button>
      {primaryTools.map((tool) => <button type="button" key={tool.id} className={`nav-item ${activeTool === tool.id ? 'is-active' : ''}`} onClick={() => onSelect(tool.id)}><span>{tool.icon}</span> {tool.label}</button>)}
    </nav>
  );
}
