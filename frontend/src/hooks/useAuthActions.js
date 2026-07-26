// 로그인·회원가입·로그아웃 상태 처리
import { request } from '../api/client';

export function useAuthActions({ authMode, authForm, token, setAuthMode, setAuthForm, setAuthError, setBusy, setToken, setUser, setActiveChatId, setMessages, setChats, setGuestMessages, setQuizSourceChatId }) {
  const closeAuth = () => {
    setAuthMode(null);
    setAuthForm({ username: '', password: '' });
    setAuthError('');
  };

  const submitAuth = async (event) => {
    event.preventDefault();
    setBusy(true);
    setAuthError('');
    try {
      const data = await request(`/auth/${authMode}`, { method: 'POST', body: JSON.stringify(authForm) });
      localStorage.setItem('study_token', data.token);
      setToken(data.token); setUser(data.user); setActiveChatId(null); setMessages([]); closeAuth();
    } catch (error) { setAuthError(error.message); } finally { setBusy(false); }
  };

  const logout = async () => {
    await request('/auth/logout', { method: 'POST' }, token).catch(() => {});
    localStorage.removeItem('study_token'); setToken(null); setUser(null); setChats([]); setActiveChatId(null); setMessages([]); setGuestMessages([]); setQuizSourceChatId(null);
  };

  return { closeAuth, submitAuth, logout };
}
