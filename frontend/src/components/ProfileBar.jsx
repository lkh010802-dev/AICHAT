// 상단 도구·프로필
export default function ProfileBar({ utilityTools, activeTool, onSelect, user, onLogout, onLogin }) {
  return (
    <div className="profile-area">
      <div className="utility-actions" aria-label="도구 바로가기">
        {utilityTools.map((tool) => <button type="button" key={tool.id} className={`utility-button ${activeTool === tool.id ? 'is-active' : ''}`} onClick={() => onSelect(tool.id)}><span>{tool.icon}</span>{tool.label}</button>)}
      </div>
      {user ? <><span className="welcome-user">{user.username}님</span><button type="button" className="login-button" onClick={onLogout}>로그아웃</button></> : <button type="button" className="login-button" onClick={onLogin}>로그인</button>}
      <div className="avatar" aria-label="프로필">{user ? user.username.slice(0, 1).toUpperCase() : '게'}</div>
    </div>
  );
}
