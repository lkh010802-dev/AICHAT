import { Fragment, useEffect, useMemo, useRef, useState } from 'react';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8001';
const GUEST_STORAGE_KEY = 'study_guest_chats_v1';
const MAX_GUEST_CHATS = 20;
const MAX_MESSAGES_PER_GUEST_CHAT = 80;

const tools = [
  { id: 'preview', label: '예습', icon: '✦' },
  { id: 'review', label: '복습', icon: '↻' },
  { id: 'quiz', label: '퀴즈', icon: '✓' },
  { id: 'mistakes', label: '오답노트', icon: '▤' },
  { id: 'calculator', label: '계산기', icon: '＋' },
];

const welcomeMessage = {
  role: 'assistant',
  content: '안녕하세요! 저는 여러분의 공부를 함께 정리하는 스터디메이트 선생님이에요. 🌱\n\n지금 배우는 내용이나 막힌 코드를 보내주시면 원인부터 차근차근 살펴보고, 다음에 배우면 좋은 내용까지 제안해 드릴게요. 예습·복습·퀴즈·오답노트도 편하게 사용해 보세요.',
};

function InlineMessageText({ text }) {
  const parts = String(text || '').split(/(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`)/g).filter(Boolean);
  return <>{parts.map((part, index) => {
    if (/^\*\*[^*]+\*\*$/.test(part) || /^__[^_]+__$/.test(part)) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (/^`[^`]+`$/.test(part)) return <code key={index}>{part.slice(1, -1)}</code>;
    return <Fragment key={index}>{part}</Fragment>;
  })}</>;
}

function FormattedMessage({ content }) {
  const blocks = String(content || '').split(/\n{2,}/).map((block) => block.trim()).filter(Boolean);
  return <div className="formatted-message">{blocks.map((block, blockIndex) => {
    const lines = block.split('\n').map((line) => line.trim()).filter(Boolean);
    const unordered = lines.length > 0 && lines.every((line) => /^[-*•]\s+/.test(line));
    const ordered = lines.length > 0 && lines.every((line) => /^\d+[.)]\s+/.test(line));
    if (unordered || ordered) {
      const List = unordered ? 'ul' : 'ol';
      return <List key={`list-${blockIndex}`}>{lines.map((line, lineIndex) => <li key={`${blockIndex}-${lineIndex}`}><InlineMessageText text={line.replace(unordered ? /^[-*•]\s+/ : /^\d+[.)]\s+/, '')} /></li>)}</List>;
    }
    if (block.startsWith('```')) {
      return <pre key={`code-${blockIndex}`}><code>{block.replace(/^```[\w-]*\n?/, '').replace(/```$/, '').trim()}</code></pre>;
    }
    const heading = lines[0]?.match(/^(#{1,3})\s+(.+)$/);
    const boldHeading = /^\*\*[^*]+\*\*$/.test(lines[0] || '') || /^__[^_]+__$/.test(lines[0] || '');
    if (heading || boldHeading) {
      const title = heading ? heading[2] : lines[0].slice(2, -2);
      const remainder = lines.slice(1);
      return <div className="message-section" key={`heading-${blockIndex}`}><h3 className="message-heading"><InlineMessageText text={title} /></h3>{remainder.length > 0 && <p>{remainder.map((line, lineIndex) => <Fragment key={`${blockIndex}-remainder-${lineIndex}`}>{lineIndex > 0 && <br />}{<InlineMessageText text={line} />}</Fragment>)}</p>}</div>;
    }
    return <p key={`paragraph-${blockIndex}`}>{lines.map((line, lineIndex) => <Fragment key={`${blockIndex}-${lineIndex}`}>{lineIndex > 0 && <br />}{<InlineMessageText text={line} />}</Fragment>)}</p>;
  })}</div>;
}

async function request(path, options = {}, token = null) {
  const isMultipart = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers = { ...(options.body && !isMultipart ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new Error('서버에 연결할 수 없습니다. 백엔드가 실행 중인지 확인해 주세요.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || '요청을 처리하지 못했습니다.');
  return data;
}

async function streamRequest(path, body, token, onDelta) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method: 'POST', headers, body: JSON.stringify(body) });
  } catch {
    throw new Error('서버에 연결할 수 없습니다. 백엔드가 실행 중인지 확인해 주세요.');
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || '스트리밍 요청을 처리하지 못했습니다.');
  }
  if (!response.body) throw new Error('브라우저가 스트리밍 응답을 지원하지 않습니다.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let completed = null;
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const events = buffer.split('\n\n');
    buffer = events.pop() || '';
    for (const event of events) {
      const line = event.split('\n').find((item) => item.startsWith('data: '));
      if (!line) continue;
      const data = JSON.parse(line.slice(6));
      if (data.type === 'delta') onDelta(data.content);
      if (data.type === 'error') throw new Error(data.message);
      if (data.type === 'done') completed = data;
    }
    if (done) break;
  }
  if (!completed) throw new Error('AI 스트리밍 응답이 끝나지 않았습니다.');
  return completed;
}

function App() {
  const [activeTool, setActiveTool] = useState('chat');
  const [message, setMessage] = useState('');
  const [token, setToken] = useState(() => localStorage.getItem('study_token'));
  const [user, setUser] = useState(null);
  const [chats, setChats] = useState([]);
  const [guestChats, setGuestChats] = useState(() => {
    try {
      const stored = JSON.parse(localStorage.getItem(GUEST_STORAGE_KEY) || '[]');
      return Array.isArray(stored) ? stored : [];
    } catch {
      return [];
    }
  });
  const [activeChatId, setActiveChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [guestMessages, setGuestMessages] = useState([welcomeMessage]);
  const [documents, setDocuments] = useState([]);
  const [allDocuments, setAllDocuments] = useState([]);
  const [loadingAllDocuments, setLoadingAllDocuments] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [codeQuery, setCodeQuery] = useState('');
  const [codeResults, setCodeResults] = useState([]);
  const [searchingCode, setSearchingCode] = useState(false);
  const [quizTopic, setQuizTopic] = useState('');
  const [quizData, setQuizData] = useState(null);
  const [quizAnswers, setQuizAnswers] = useState({});
  const [quizLoading, setQuizLoading] = useState(false);
  const [quizSourceChatId, setQuizSourceChatId] = useState(null);
  const [previewTopic, setPreviewTopic] = useState('');
  const [previewLevel, setPreviewLevel] = useState('초급');
  const [previewData, setPreviewData] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [webQuery, setWebQuery] = useState('');
  const [webData, setWebData] = useState(null);
  const [webLoading, setWebLoading] = useState(false);
  const [calculatorExpression, setCalculatorExpression] = useState('');
  const [calculatorResult, setCalculatorResult] = useState(null);
  const [calculatorLoading, setCalculatorLoading] = useState(false);
  const [mistakes, setMistakes] = useState([]);
  const [loadingMistakes, setLoadingMistakes] = useState(false);
  const [savedMistakes, setSavedMistakes] = useState({});
  const [authMode, setAuthMode] = useState(null);
  const [authForm, setAuthForm] = useState({ username: '', password: '' });
  const [authError, setAuthError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const [retryAction, setRetryAction] = useState(null);
  const [copiedMessageId, setCopiedMessageId] = useState(null);
  const [speakingMessageId, setSpeakingMessageId] = useState(null);
  const chatPanelRef = useRef(null);

  const displayChats = user ? chats : guestChats;
  const displayMessages = user ? messages : guestMessages;
  const lastMessageContent = displayMessages[displayMessages.length - 1]?.content || '';
  const activeToolLabel = tools.find((tool) => tool.id === activeTool)?.label;
  const currentChatKind = ['preview', 'review', 'quiz', 'mistakes'].includes(activeTool) ? activeTool : 'chat';

  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => {
      setNotice(null);
      setRetryAction(null);
    }, 8000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (user) return;
    try {
      const compactChats = guestChats.slice(0, MAX_GUEST_CHATS).map((chat) => ({
        ...chat,
        messages: (chat.messages || []).slice(-MAX_MESSAGES_PER_GUEST_CHAT),
      }));
      localStorage.setItem(GUEST_STORAGE_KEY, JSON.stringify(compactChats));
    } catch {
      // Storage quota errors should not interrupt chatting as a guest.
    }
  }, [guestChats, user]);

  const clearNotice = () => {
    setNotice(null);
    setRetryAction(null);
  };

  const showError = (error, retry = null) => {
    setNotice({ type: 'error', message: error?.message || '요청을 처리하지 못했습니다.' });
    setRetryAction(() => retry);
  };

  useEffect(() => () => window.speechSynthesis?.cancel(), []);

  useEffect(() => {
    if (activeTool !== 'chat' || !chatPanelRef.current) return undefined;
    const frame = window.requestAnimationFrame(() => {
      const panel = chatPanelRef.current;
      if (panel) panel.scrollTop = panel.scrollHeight;
    });
    return () => window.cancelAnimationFrame(frame);
  }, [activeTool, displayMessages.length, lastMessageContent, busy]);

  const copyMessage = async (content, messageId) => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('이 브라우저에서는 복사 기능을 지원하지 않습니다.');
      await navigator.clipboard.writeText(content);
      setCopiedMessageId(messageId);
      window.setTimeout(() => setCopiedMessageId((current) => (current === messageId ? null : current)), 1800);
    } catch (error) {
      showError(error);
    }
  };

  const speakMessage = (content, messageId) => {
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
      showError(new Error('이 브라우저에서는 음성 재생을 지원하지 않습니다.'));
      return;
    }
    if (speakingMessageId === messageId) {
      window.speechSynthesis.cancel();
      setSpeakingMessageId(null);
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new window.SpeechSynthesisUtterance(content);
    utterance.lang = 'ko-KR';
    utterance.onend = () => setSpeakingMessageId((current) => (current === messageId ? null : current));
    utterance.onerror = () => {
      setSpeakingMessageId(null);
      showError(new Error('음성 재생을 시작하지 못했습니다.'));
    };
    setSpeakingMessageId(messageId);
    window.speechSynthesis.speak(utterance);
  };

  useEffect(() => {
    if (!token) {
      setUser(null);
      setChats([]);
      return;
    }

    Promise.all([request('/auth/me', {}, token), request('/chats', {}, token)])
      .then(([me, storedChats]) => {
        setUser(me);
        setChats(storedChats);
      })
      .catch(() => {
        localStorage.removeItem('study_token');
        setToken(null);
      });
  }, [token]);

  useEffect(() => {
    if (!user || !activeChatId || activeTool !== 'review') {
      setDocuments([]);
      setCodeResults([]);
      return;
    }
    request(`/chats/${activeChatId}/documents`, {}, token).then(setDocuments).catch(() => setDocuments([]));
  }, [user, activeChatId, activeTool, token]);

  useEffect(() => {
    if (!user || activeTool !== 'materials') {
      setAllDocuments([]);
      return;
    }
    setLoadingAllDocuments(true);
    request('/documents', {}, token)
      .then(setAllDocuments)
      .catch(() => setAllDocuments([]))
      .finally(() => setLoadingAllDocuments(false));
  }, [user, activeTool, token]);

  useEffect(() => {
    if (!user || activeTool !== 'mistakes') {
      setMistakes([]);
      return;
    }
    setLoadingMistakes(true);
    request('/mistakes', {}, token)
      .then(setMistakes)
      .catch(() => setMistakes([]))
      .finally(() => setLoadingMistakes(false));
  }, [user, activeTool, token]);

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
      setToken(data.token);
      setUser(data.user);
      closeAuth();
    } catch (error) {
      setAuthError(error.message);
    } finally {
      setBusy(false);
    }
  };

  const logout = async () => {
    await request('/auth/logout', { method: 'POST' }, token).catch(() => {});
    localStorage.removeItem('study_token');
    setToken(null);
    setUser(null);
    setChats([]);
    setActiveChatId(null);
    setMessages([]);
    setGuestMessages([welcomeMessage]);
    setQuizSourceChatId(null);
  };

  const createChat = async (kind = currentChatKind) => {
    if (!user) {
      const guestId = `guest-${Date.now()}`;
      const newChat = { id: guestId, title: '새 채팅', kind, messages: [welcomeMessage] };
      setGuestChats((current) => [newChat, ...current]);
      setActiveChatId(guestId);
      setGuestMessages([welcomeMessage]);
      return guestId;
    }

    const newChat = await request('/chats', { method: 'POST', body: JSON.stringify({ kind }) }, token);
    setChats((current) => [newChat, ...current]);
    setActiveChatId(newChat.id);
    setMessages([]);
    setActiveTool(kind === 'chat' ? 'chat' : kind);
    return newChat.id;
  };

  const openChat = async (chat) => {
    clearNotice();
    setActiveChatId(chat.id);
    setActiveTool(chat.kind || 'chat');
    if (!user) {
      setGuestMessages(chat.messages || [welcomeMessage]);
      return;
    }
    try {
      setMessages(await request(`/chats/${chat.id}/messages`, {}, token));
    } catch (error) {
      setMessages([]);
      showError(error, () => openChat(chat));
    }
  };

  const renameChat = async (chat) => {
    const title = window.prompt('채팅방 이름을 입력하세요.', chat.title);
    if (!title?.trim()) return;
    if (!user) {
      setGuestChats((current) => current.map((item) => (item.id === chat.id ? { ...item, title: title.trim() } : item)));
      return;
    }
    const updated = await request(`/chats/${chat.id}`, { method: 'PATCH', body: JSON.stringify({ title: title.trim() }) }, token);
    setChats((current) => current.map((item) => (item.id === chat.id ? updated : item)));
  };

  const deleteChat = async (chat) => {
    if (!window.confirm(`'${chat.title}' 채팅방을 삭제할까요?`)) return;
    if (!user) {
      setGuestChats((current) => current.filter((item) => item.id !== chat.id));
    } else {
      await request(`/chats/${chat.id}`, { method: 'DELETE' }, token);
      setChats((current) => current.filter((item) => item.id !== chat.id));
    }
    if (activeChatId === chat.id) {
      setActiveChatId(null);
      user ? setMessages([]) : setGuestMessages([welcomeMessage]);
    }
  };

  const uploadFiles = async (event) => {
    const selected = Array.from(event.target.files || []);
    event.target.value = '';
    if (!selected.length) return;
    if (!user) {
      window.alert('자료를 저장하려면 먼저 로그인해 주세요.');
      return;
    }
    if (!activeChatId || activeTool !== 'review') {
      window.alert('자료 파일은 복습방에서만 업로드할 수 있습니다. 먼저 복습방을 만들어 주세요.');
      return;
    }
    const formData = new FormData();
    selected.forEach((file) => formData.append('files', file));
    setUploading(true);
    try {
      const added = await request(`/chats/${activeChatId}/documents`, { method: 'POST', body: formData }, token);
      setDocuments((current) => [...added, ...current]);
    } catch (error) {
      showError(error);
    } finally {
      setUploading(false);
    }
  };

  const searchCode = async (event) => {
    event.preventDefault();
    if (!codeQuery.trim() || !user || !activeChatId || activeTool !== 'review') return;
    clearNotice();
    setSearchingCode(true);
    try {
      setCodeResults(await request(`/chats/${activeChatId}/code-search`, { method: 'POST', body: JSON.stringify({ query: codeQuery.trim() }) }, token));
    } catch (error) {
      showError(error, () => searchCode({ preventDefault() {} }));
    } finally {
      setSearchingCode(false);
    }
  };

  const generateQuiz = async (event) => {
    event.preventDefault();
    if (!quizTopic.trim() || quizLoading) return;
    clearNotice();
    setQuizLoading(true);
    setQuizAnswers({});
    try {
      const path = quizSourceChatId ? `/chats/${quizSourceChatId}/quiz` : '/tools/quiz';
      setQuizData(await request(path, { method: 'POST', body: JSON.stringify({ topic: quizTopic.trim(), count: 5 }) }, token));
    } catch (error) {
      showError(error, () => generateQuiz({ preventDefault() {} }));
    } finally {
      setQuizLoading(false);
    }
  };

  const openQuizFromTopic = (topic, sourceChatId = null) => {
    const nextTopic = topic?.trim();
    if (!nextTopic) return;
    setQuizTopic(nextTopic);
    setQuizSourceChatId(sourceChatId);
    setQuizData(null);
    setQuizAnswers({});
    setActiveTool('quiz');
    setActiveChatId(null);
    user ? setMessages([]) : setGuestMessages([welcomeMessage]);
  };

  const generatePreview = async (event) => {
    event.preventDefault();
    if (!previewTopic.trim() || previewLoading) return;
    clearNotice();
    setPreviewLoading(true);
    try {
      setPreviewData(await request('/tools/preview', {
        method: 'POST',
        body: JSON.stringify({ topic: previewTopic.trim(), level: previewLevel }),
      }));
    } catch (error) {
      showError(error, () => generatePreview({ preventDefault() {} }));
    } finally {
      setPreviewLoading(false);
    }
  };

  const searchWeb = async (event) => {
    event.preventDefault();
    if (!webQuery.trim() || webLoading) return;
    clearNotice();
    setWebLoading(true);
    try {
      setWebData(await request('/tools/web-search', {
        method: 'POST',
        body: JSON.stringify({ query: webQuery.trim() }),
      }));
    } catch (error) {
      showError(error, () => searchWeb({ preventDefault() {} }));
    } finally {
      setWebLoading(false);
    }
  };

  const calculate = async (event) => {
    event.preventDefault();
    if (!calculatorExpression.trim() || calculatorLoading) return;
    clearNotice();
    setCalculatorLoading(true);
    try {
      setCalculatorResult(await request('/tools/calculator', {
        method: 'POST',
        body: JSON.stringify({ expression: calculatorExpression.trim() }),
      }));
    } catch (error) {
      setCalculatorResult({ error: error.message });
      showError(error, () => calculate({ preventDefault() {} }));
    } finally {
      setCalculatorLoading(false);
    }
  };

  const saveMistake = async (question, questionIndex) => {
    if (!user) {
      window.alert('로그인 후 오답노트를 사용할 수 있습니다.');
      return;
    }
    const answerValue = quizAnswers[questionIndex];
    const isShortAnswer = question.question_type === 'short_answer';
    if (answerValue === undefined || (isShortAnswer ? !String(answerValue).trim() : answerValue === question.answer_index)) return;
    const userAnswer = isShortAnswer ? String(answerValue).trim() : question.options[answerValue];
    const correctAnswer = isShortAnswer ? (question.answer || '모범 답안을 확인할 수 없습니다.') : question.options[question.answer_index];
    clearNotice();
    try {
      const saved = await request('/mistakes', {
        method: 'POST',
        body: JSON.stringify({
          topic: quizTopic.trim() || quizData?.title || '오늘의 퀴즈',
          question: question.question,
          user_answer: userAnswer,
          correct_answer: correctAnswer,
          explanation: question.explanation,
        }),
      }, token);
      setSavedMistakes((current) => ({ ...current, [questionIndex]: true }));
      setMistakes((current) => [saved, ...current.filter((item) => item.id !== saved.id)]);
    } catch (error) {
      showError(error, () => saveMistake(question, questionIndex));
    }
  };

  const deleteMistake = async (mistakeId) => {
    clearNotice();
    try {
      await request(`/mistakes/${mistakeId}`, { method: 'DELETE' }, token);
      setMistakes((current) => current.filter((item) => item.id !== mistakeId));
    } catch (error) {
      showError(error, () => deleteMistake(mistakeId));
    }
  };

  const handleComposerKeyDown = (event) => {
    if (event.key !== 'Enter' || event.isComposing || event.nativeEvent?.isComposing) return;
    event.preventDefault();
    if (event.ctrlKey) {
      const input = event.currentTarget;
      const start = input.selectionStart ?? message.length;
      const end = input.selectionEnd ?? start;
      const nextMessage = `${message.slice(0, start)}\n${message.slice(end)}`;
      setMessage(nextMessage);
      window.requestAnimationFrame(() => {
        input.selectionStart = start + 1;
        input.selectionEnd = start + 1;
      });
      return;
    }
    if (!busy) sendMessage(event);
  };

  const sendMessage = async (event, retryContent = null) => {
    event.preventDefault();
    const content = (retryContent ?? message).trim();
    if (!content || busy) return;
    clearNotice();
    setBusy(true);
    setMessage('');
    try {
      if (user) {
        const chatId = activeChatId || await createChat();
        const streamId = `stream-${Date.now()}`;
        setMessages((current) => [...current, { id: `${streamId}-user`, role: 'user', content }, { id: streamId, role: 'assistant', content: '' }]);
        const reply = await streamRequest(`/chats/${chatId}/messages/stream`, { content }, token, (delta) => {
          setMessages((current) => current.map((item) => (item.id === streamId ? { ...item, content: `${item.content || ''}${delta}` } : item)));
        });
        setMessages((current) => [...current.filter((item) => item.id !== streamId && item.id !== `${streamId}-user`), reply.user_message, reply.assistant_message]);
        setChats(await request('/chats', {}, token));
      } else {
        const streamId = `stream-${Date.now()}`;
        const hadActiveChat = Boolean(activeChatId);
        const guestId = activeChatId || `guest-${Date.now()}`;
        const nextUser = { id: `${streamId}-user`, role: 'user', content };
        const history = guestMessages.slice(-12);
        setActiveChatId(guestId);
        setGuestMessages((current) => [...current, nextUser, { id: streamId, role: 'assistant', content: '' }]);
        const reply = await streamRequest('/guest/message/stream', { content, history }, null, (delta) => {
          setGuestMessages((current) => current.map((item) => (item.id === streamId ? { ...item, content: `${item.content || ''}${delta}` } : item)));
        });
        const nextMessages = [...guestMessages, nextUser, reply.assistant_message];
        setGuestMessages(nextMessages);
        if (hadActiveChat) {
          setGuestChats((current) => current.map((chat) => (chat.id === guestId ? { ...chat, messages: nextMessages } : chat)));
        } else {
          setGuestChats((current) => [{ id: guestId, title: content.slice(0, 30), kind: currentChatKind, messages: nextMessages }, ...current]);
        }
      }
    } catch (error) {
      const setCurrentMessages = user ? setMessages : setGuestMessages;
      setCurrentMessages((current) => [...current, { role: 'assistant', content: `오류가 발생했습니다: ${error.message}` }]);
      showError(error, () => sendMessage({ preventDefault() {} }, content));
    } finally {
      setBusy(false);
    }
  };

  const selectTool = (toolId) => {
    setActiveTool(toolId);
    setActiveChatId(null);
    setQuizSourceChatId(null);
    user ? setMessages([]) : setGuestMessages([welcomeMessage]);
  };

  const renderedChats = useMemo(() => displayChats.slice(0, 5), [displayChats]);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-scroll-area">
        <div className="brand"><span className="brand-mark">✦</span><span>스터디메이트</span></div>
        <button className="new-chat-button" onClick={() => createChat()}>＋ 새 채팅</button>

        <nav className="primary-nav" aria-label="주요 메뉴">
          <button className={`nav-item ${activeTool === 'chat' ? 'is-active' : ''}`} onClick={() => selectTool('chat')}><span>▣</span> 채팅</button>
          {tools.map((tool) => <button key={tool.id} className={`nav-item ${activeTool === tool.id ? 'is-active' : ''}`} onClick={() => selectTool(tool.id)}><span>{tool.icon}</span> {tool.label}</button>)}
          <button className={`nav-item ${activeTool === 'materials' ? 'is-active' : ''}`} onClick={() => selectTool('materials')}><span>□</span> 자료실</button>
        </nav>

        <div className="sidebar-divider" />
        <section className="recent-section">
          <div className="section-label">최근 채팅</div>
          {renderedChats.length === 0 && <div className="empty-chats">아직 채팅방이 없습니다.</div>}
          {renderedChats.map((chat) => (
            <div className={`recent-chat-row ${activeChatId === chat.id ? 'is-selected' : ''}`} key={chat.id}>
              <button className="recent-chat" onClick={() => openChat(chat)}><span>{chat.title}</span><small>{chat.kind === 'review' ? '복습' : chat.kind === 'preview' ? '예습' : '채팅'}</small></button>
              <div className="chat-actions"><button onClick={() => renameChat(chat)} aria-label="이름 변경">✎</button><button onClick={() => deleteChat(chat)} aria-label="삭제">×</button></div>
            </div>
          ))}
          {renderedChats.length > 0 && <button className="view-all">전체 채팅 보기 <span>›</span></button>}
        </section>

        </div>
        <div className="mascot-placeholder"><div className="mascot-orbit">✦</div><div><strong>공부 친구</strong><p>마스코트가 곧 찾아올게요.</p></div></div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div><div className="eyebrow">AI 수업 도우미</div><h1>{activeTool === 'chat' ? '무엇이든 물어보세요' : activeToolLabel || '자료실'}</h1></div>
          <div className="profile-area"><button className="icon-button" aria-label="검색">⌕</button>{user ? <><span className="welcome-user">{user.username}님</span><button className="login-button" onClick={logout}>로그아웃</button></> : <button className="login-button" onClick={() => { setAuthMode('login'); setAuthError(''); }}>로그인</button>}<div className="avatar" aria-label="프로필">{user ? user.username.slice(0, 1).toUpperCase() : '게'}</div></div>
        </header>

        {notice && <div className="app-notice app-notice-error" role="alert"><span>{notice.message}</span><div className="app-notice-actions">{retryAction && <button type="button" onClick={() => { const retry = retryAction; clearNotice(); retry(); }}>다시 시도</button>}<button type="button" className="notice-dismiss" onClick={clearNotice} aria-label="알림 닫기">×</button></div></div>}

        <div className={`content-area ${activeTool === 'chat' ? 'is-chat' : 'is-tool'}`}>
          {activeTool === 'preview' && previewData && <div className="tool-quick-actions"><span>예습 내용을 확인했나요? 바로 퀴즈로 점검해 보세요.</span><button type="button" onClick={() => openQuizFromTopic(previewTopic || previewData.title)}>이 주제로 퀴즈 만들기</button></div>}
          {activeTool === 'review' && documents.length > 0 && <div className="tool-quick-actions"><span>연결된 수업자료에서 핵심 내용을 뽑아 퀴즈를 만들어 보세요.</span><button type="button" onClick={() => openQuizFromTopic(documents.map((document) => document.filename).join(', ') + ' 핵심 내용', activeChatId)}>자료 기반 퀴즈</button></div>}
          {activeTool === 'preview' && <section className="preview-card"><div className="preview-heading"><div><strong>예습 도우미</strong><span>배우기 전에 필요한 개념과 학습 순서를 정리해 드립니다.</span></div><span className="preview-badge">AI 학습 설계</span></div><form className="preview-form" onSubmit={generatePreview}><input value={previewTopic} onChange={(event) => setPreviewTopic(event.target.value)} placeholder="예: 파이썬 객체지향 프로그래밍 또는 지금까지 배운 내용" /><select value={previewLevel} onChange={(event) => setPreviewLevel(event.target.value)}><option>초급</option><option>중급</option><option>고급</option></select><button disabled={previewLoading}>{previewLoading ? '정리 중...' : '예습 시작'}</button></form>{previewData && <div className="preview-result"><h2>{previewData.title}</h2><p className="preview-overview">{previewData.overview}</p><div className="preview-columns"><div><h3>먼저 알면 좋은 것</h3><ul>{previewData.prerequisites.map((item) => <li key={item}>{item}</li>)}</ul></div><div><h3>핵심 개념</h3><ul>{previewData.key_points.map((item) => <li key={item}>{item}</li>)}</ul></div></div><div className="preview-plan"><h3>추천 학습 순서</h3><ol>{previewData.study_plan.map((item) => <li key={item}>{item}</li>)}</ol></div>{previewData.next_topics?.length > 0 && <div className="preview-next-topics"><h3>다음에 배울 후보</h3><p>원하는 방향을 고르면 그 주제부터 함께 시작할게요.</p><div>{previewData.next_topics.map((item) => <button type="button" key={item} onClick={() => { setPreviewTopic(item); setQuizTopic(item); }}>{item}</button>)}</div></div>}{previewData.teacher_tip && <div className="preview-teacher-tip">💡 {previewData.teacher_tip}</div>}</div>}</section>}

          {activeTool === 'materials' && <section className="materials-card"><div className="materials-heading"><div><strong>자료실</strong><span>복습방에 등록한 수업자료를 한곳에서 확인합니다.</span></div><span className="materials-badge">내 자료</span></div>{!user ? <div className="materials-empty">로그인하면 복습 자료가 안전하게 저장되고 자료실에서 다시 확인할 수 있습니다.</div> : loadingAllDocuments ? <div className="materials-empty">자료를 불러오는 중...</div> : allDocuments.length === 0 ? <div className="materials-empty">아직 등록한 자료가 없습니다. 복습 메뉴에서 PDF, TXT, MD, PY 파일을 첨부해 보세요.</div> : <div className="materials-list">{allDocuments.map((document) => <article className="material-item" key={document.id}><div className="material-icon">{document.filename.toLowerCase().endsWith('.py') ? 'PY' : document.filename.toLowerCase().endsWith('.pdf') ? 'PDF' : 'TXT'}</div><div className="material-info"><strong>{document.filename}</strong><span>{document.chat_title} · {document.chunk_count}개 검색 단위</span></div><button onClick={() => { const chat = chats.find((item) => item.id === document.chat_id); if (chat) openChat(chat); }}>복습방 열기</button></article>)}</div>}</section>}

          {activeTool === 'calculator' && <section className="calculator-card"><div className="calculator-heading"><div><strong>계산기</strong><span>수식 계산이 필요할 때 빠르게 사용하세요.</span></div><span className="calculator-badge">AI 비용 없음</span></div><form className="calculator-form" onSubmit={calculate}><input value={calculatorExpression} onChange={(event) => setCalculatorExpression(event.target.value)} placeholder="예: (25 * 4) / 2 + 10" /><button disabled={calculatorLoading}>{calculatorLoading ? '계산 중...' : '계산'}</button></form><div className="calculator-help">사용 가능: +, -, *, /, //, %, ** 및 괄호</div>{calculatorResult && <div className={`calculator-result ${calculatorResult.error ? 'has-error' : ''}`}>{calculatorResult.error ? calculatorResult.error : <><span>{calculatorResult.expression}</span><strong>= {calculatorResult.result}</strong></>}</div>}</section>}

          {activeTool === 'quiz' && (
            <section className="quiz-card">
              <div className="quiz-heading"><div><strong>오늘의 퀴즈</strong><span>객관식과 서술형을 섞어 5문제를 만들어 드립니다.</span></div><span className="quiz-badge">Structured Output</span></div>
              <form className="quiz-form" onSubmit={generateQuiz}><input value={quizTopic} onChange={(event) => setQuizTopic(event.target.value)} placeholder="예: 파이썬 함수와 매개변수" /><button disabled={quizLoading}>{quizLoading ? '생성 중...' : '퀴즈 생성'}</button></form>
              {quizData && <div className="quiz-list"><div className="quiz-result-title"><strong>{quizData.title}</strong><span>{Object.keys(quizAnswers).length > 0 ? `${quizData.questions.filter((question, index) => question.question_type === 'short_answer' ? Boolean(quizAnswers[index]) : quizAnswers[index] === question.answer_index).length} / ${quizData.questions.length} 확인` : '문제를 풀어보세요'}</span></div>
                {quizData.questions.map((question, questionIndex) => {
                  const isShortAnswer = question.question_type === 'short_answer';
                  const answered = quizAnswers[questionIndex] !== undefined;
                  const selectedIndex = quizAnswers[questionIndex];
                  const correct = !isShortAnswer && selectedIndex === question.answer_index;
                  return <article className="quiz-question" key={`${question.question}-${questionIndex}`}><div className="quiz-question-label"><span>{isShortAnswer ? '서술형' : '객관식'}</span><strong>{questionIndex + 1}. {question.question}</strong></div>
                    {isShortAnswer ? <div className="quiz-short-answer"><textarea value={selectedIndex || ''} onChange={(event) => setQuizAnswers((current) => ({ ...current, [questionIndex]: event.target.value }))} placeholder="내 말로 답을 작성해 보세요." rows="3" /><span>답을 작성하면 모범 답안과 비교할 수 있습니다.</span></div> : <div className="quiz-options">{question.options.map((option, optionIndex) => { const selected = selectedIndex === optionIndex; const optionCorrect = answered && optionIndex === question.answer_index; return <button type="button" key={option} className={`${selected ? 'is-selected' : ''} ${optionCorrect ? 'is-correct' : ''}`} onClick={() => setQuizAnswers((current) => ({ ...current, [questionIndex]: optionIndex }))}>{option}</button>; })}</div>}
                    {answered && <div className="quiz-explanation"><strong>{isShortAnswer ? '모범 답안을 확인해 보세요.' : correct ? '정답입니다. 잘 이해했어요! 🎉' : `정답: ${question.options[question.answer_index]}`}</strong>{isShortAnswer && <span className="quiz-model-answer">모범 답안: {question.answer}</span>}<span>{question.explanation}</span>{(!correct || isShortAnswer) && (user ? (savedMistakes[questionIndex] ? <small className="mistake-saved">오답노트에 저장했습니다.</small> : <button type="button" className="mistake-save-button" onClick={() => saveMistake(question, questionIndex)}>오답노트에 저장</button>) : <small className="mistake-saved">로그인 후 저장할 수 있습니다.</small>)}</div>}
                  </article>;
                })}
              </div>}
            </section>
          )}

          {activeTool === 'review' && <section className="documents-card"><div><strong>복습 자료</strong><span>{documents.length ? `${documents.length}개 파일이 연결됨` : 'PDF, TXT, MD, PY 파일을 첨부하세요.'}</span></div><label className="documents-upload-button"><input type="file" multiple accept=".pdf,.txt,.md,.py" onChange={uploadFiles} disabled={uploading} />{uploading ? '처리 중...' : '＋ 자료 첨부'}</label>{documents.length > 0 && <div className="document-list">{documents.map((document) => <span key={document.id}>▧ {document.filename}</span>)}</div>}{documents.some((document) => document.filename.toLowerCase().endsWith('.py')) && <><form className="code-search-form" onSubmit={searchCode}><input value={codeQuery} onChange={(event) => setCodeQuery(event.target.value)} placeholder="업로드한 .py 파일에서 검색" /><button disabled={searchingCode}>{searchingCode ? '검색 중...' : '코드 검색'}</button></form>{codeResults.length > 0 && <div className="code-results">{codeResults.map((result, index) => <div className="code-result" key={`${result.filename}-${result.line}-${index}`}><strong>{result.filename} · {result.line}번째 줄</strong><pre>{result.snippet}</pre></div>)}</div>}{codeQuery && !searchingCode && codeResults.length === 0 && <div className="code-empty">검색 결과가 없습니다.</div>}</>}</section>}

          {activeTool === 'mistakes' && <section className="mistakes-card"><div className="mistakes-heading"><div><strong>오답노트</strong><span>퀴즈에서 틀린 문제를 모아 다시 확인해 보세요.</span></div><span className="mistakes-badge">로그인 저장</span></div>{!user ? <div className="mistake-empty">로그인하면 틀린 문제를 저장하고 복습할 수 있습니다.</div> : loadingMistakes ? <div className="mistake-empty">오답노트를 불러오는 중...</div> : mistakes.length === 0 ? <div className="mistake-empty">아직 저장된 오답이 없습니다. 퀴즈를 풀고 틀린 문제를 저장해 보세요.</div> : <div className="mistake-list">{mistakes.map((mistake) => <article className="mistake-item" key={mistake.id}><div className="mistake-head"><strong>{mistake.topic}</strong><button className="mistake-delete" onClick={() => deleteMistake(mistake.id)}>삭제</button></div><p className="mistake-question">{mistake.question}</p><div className="mistake-answer"><span>내 답: {mistake.user_answer}</span><span>정답: {mistake.correct_answer}</span></div><div className="mistake-explanation">{mistake.explanation}</div></article>)}</div>}</section>}

          {activeTool === 'materials' && <section className="web-search-card"><div className="web-search-heading"><div><strong>수업자료 웹 검색</strong><span>최신 자료가 필요할 때 웹을 검색하고 출처를 확인합니다.</span></div><span className="web-search-badge">OpenAI Web Search</span></div><form className="web-search-form" onSubmit={searchWeb}><input value={webQuery} onChange={(event) => setWebQuery(event.target.value)} placeholder="예: 2026년 파이썬 최신 문법" /><button disabled={webLoading}>{webLoading ? '검색 중...' : '웹 검색'}</button></form>{webData && <div className="web-result"><p>{webData.answer}</p>{webData.sources?.length > 0 && <div className="web-sources"><strong>출처</strong>{webData.sources.map((source) => <a href={source.url} target="_blank" rel="noreferrer" key={source.url}>{source.title}</a>)}</div>}</div>}</section>}

          <section ref={chatPanelRef} className="chat-panel" aria-label="채팅 영역" aria-busy={busy}>
            {(displayMessages.length ? displayMessages : [welcomeMessage]).map((item, index) => (
              <div className={`message-row ${item.role === 'user' ? 'user-row' : 'assistant-row'}`} key={`${item.role}-${index}`}>
                {item.role === 'assistant' && <div className="assistant-badge">✦</div>}
                <div className={`message-bubble ${item.role === 'user' ? 'user-bubble' : 'assistant-bubble'}`}><div className="message-meta">{item.role === 'assistant' ? '스터디메이트' : '나'} <span>{index === 0 ? '지금' : ''}</span></div>{item.content ? <FormattedMessage content={item.content} /> : busy && item.role === 'assistant' ? <p className="typing-indicator" aria-label="답변 생성 중"><span />답변을 준비하고 있습니다...</p> : null}{item.sources?.length > 0 && <div className="sources-list"><strong>참고 출처</strong>{item.sources.map((source, sourceIndex) => <span key={`${source.filename}-${sourceIndex}`}>▧ {source.filename}{source.page ? ` · ${source.page}페이지` : ''}</span>)}</div>}{item.role === 'assistant' && item.content && <div className="message-actions"><button type="button" onClick={() => copyMessage(item.content, item.id || `assistant-${index}`)}>{copiedMessageId === (item.id || `assistant-${index}`) ? '복사됨' : '복사'}</button><button type="button" onClick={() => speakMessage(item.content, item.id || `assistant-${index}`)}>{speakingMessageId === (item.id || `assistant-${index}`) ? '중지' : '🔊 듣기'}</button></div>}{index === 0 && item.role === 'assistant' && <div className="suggestion-box"><strong>추천 시작</strong><span>수업자료를 첨부하거나 궁금한 내용을 질문해 보세요.</span></div>}</div>
              </div>
            ))}
          </section>

          <form className="composer" onSubmit={sendMessage} aria-busy={busy}><textarea value={message} onChange={(event) => setMessage(event.target.value)} onKeyDown={handleComposerKeyDown} placeholder="메시지를 입력하세요... (Enter 전송 · Ctrl+Enter 줄바꿈)" rows="1" disabled={busy} /><div className="composer-actions"><input id="documents-input" className="hidden-file-input" type="file" multiple accept=".pdf,.txt,.md,.py" onChange={uploadFiles} disabled={busy || uploading} /><button type="button" className="attach-button" onClick={() => document.getElementById('documents-input')?.click()} disabled={busy || uploading}>⌕ <span>{uploading ? '파일 처리 중...' : '파일 첨부'}</span></button><span className="composer-hint">{user ? '로그인 상태: 대화가 저장됩니다.' : '게스트 대화는 이 브라우저에 보관됩니다.'}</span><button type="submit" className="send-button" aria-label="보내기" disabled={busy}>{busy ? <span className="send-spinner" aria-hidden="true" /> : '➤'}</button></div></form>
        </div>
      </main>

      {authMode && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && closeAuth()}><form className="auth-modal" onSubmit={submitAuth}><button type="button" className="modal-close" onClick={closeAuth}>×</button><div className="auth-mark">✦</div><h2>{authMode === 'login' ? '다시 만나서 반가워요' : '스터디메이트 시작하기'}</h2><p>{authMode === 'login' ? '로그인하면 채팅방과 학습 기록이 저장됩니다.' : '간단한 사용자명과 비밀번호로 가입하세요.'}</p><label>사용자명<input value={authForm.username} onChange={(event) => setAuthForm({ ...authForm, username: event.target.value })} autoComplete="username" required /></label><label>비밀번호<input type="password" value={authForm.password} onChange={(event) => setAuthForm({ ...authForm, password: event.target.value })} autoComplete={authMode === 'login' ? 'current-password' : 'new-password'} required /></label>{authError && <div className="auth-error">{authError}</div>}<button className="auth-submit" disabled={busy}>{busy ? '처리 중...' : authMode === 'login' ? '로그인' : '회원가입'}</button><button type="button" className="auth-switch" onClick={() => { setAuthMode(authMode === 'login' ? 'signup' : 'login'); setAuthError(''); }}>{authMode === 'login' ? '계정이 없나요? 회원가입' : '이미 계정이 있나요? 로그인'}</button></form></div>}
    </div>
  );
}

export default App;
