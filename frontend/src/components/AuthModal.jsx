// 로그인·회원가입 모달 UI
export default function AuthModal({ mode, form, error, busy, onClose, onSubmit, onChange, onSwitch }) {
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <form className="auth-modal" onSubmit={onSubmit}>
        <button type="button" className="modal-close" onClick={onClose}>×</button>
        <div className="auth-mark">✦</div><h2>{mode === 'login' ? '다시 만나서 반가워요' : '스터디메이트 시작하기'}</h2><p>{mode === 'login' ? '로그인하면 채팅방과 학습 기록이 저장됩니다.' : '간단한 사용자명과 비밀번호로 가입하세요.'}</p>
        <label>사용자명<input value={form.username} onChange={(event) => onChange({ ...form, username: event.target.value })} autoComplete="username" required /></label>
        <label>비밀번호<input type="password" value={form.password} onChange={(event) => onChange({ ...form, password: event.target.value })} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required /></label>
        {error && <div className="auth-error">{error}</div>}
        <button type="submit" className="auth-submit" disabled={busy}>{busy ? '처리 중...' : mode === 'login' ? '로그인' : '회원가입'}</button>
        <button type="button" className="auth-switch" onClick={onSwitch}>{mode === 'login' ? '계정이 없나요? 회원가입' : '이미 계정이 있나요? 로그인'}</button>
      </form>
    </div>
  );
}
