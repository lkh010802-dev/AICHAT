// 화면 전체·채팅·학습 도구
// 전체 화면 상태와 공통 채팅 흐름을 조정하는 루트 컴포넌트
import { useEffect, useRef, useState } from 'react';
import { request, streamRequest } from './api/client';
import { studyTools } from './config/navigation';
import { useApiNotice } from './hooks/useApiNotice';
import AppSidebar from './components/AppSidebar';
import AppHeader from './components/AppHeader';
import GenerationProgress from './components/GenerationProgress';
import ToolQuickActions from './components/ToolQuickActions';
import PreviewCard from './components/PreviewCard';
import CalculatorCard from './components/CalculatorCard';
import QuizCard from './components/QuizCard';
import MaterialsCard from './components/MaterialsCard';
import ReviewCard from './components/ReviewCard';
import MistakesCard from './components/MistakesCard';
import WebSearchCard from './components/WebSearchCard';
import AuthModal from './components/AuthModal';
import ChatPanel from './components/ChatPanel';
import ChatComposer from './components/ChatComposer';
import AppNotice from './components/AppNotice';
import { useToolSelection } from './hooks/useToolSelection';
import { useAuthActions } from './hooks/useAuthActions';

const tools = [
  { id: 'preview', label: '예습', icon: '✦' },
  { id: 'review', label: '복습', icon: '↻' },
  { id: 'quiz', label: '퀴즈', icon: '✓' },
  { id: 'mistakes', label: '오답노트', icon: '▤' },
  { id: 'calculator', label: '계산기', icon: '＋' },
];

const utilityTools = [
  { id: 'calculator', label: '계산기', icon: '＋' },
  { id: 'materials', label: '자료실', icon: '□' },
];


function App() {
  const [activeTool, setActiveTool] = useState('chat');
  const [message, setMessage] = useState('');
  const [token, setToken] = useState(() => localStorage.getItem('study_token'));
  const [user, setUser] = useState(null);
  const [chats, setChats] = useState([]);
  const [guestChats, setGuestChats] = useState([]);
  const [activeChatId, setActiveChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [guestMessages, setGuestMessages] = useState([]);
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
  const [subjectiveAnswers, setSubjectiveAnswers] = useState({});
  const [subjectiveChecked, setSubjectiveChecked] = useState({});
  const [quizLoading, setQuizLoading] = useState(false);
  const [quizSourceChatId, setQuizSourceChatId] = useState(null);
  const [previewTopic, setPreviewTopic] = useState('');
  const [previewLevel, setPreviewLevel] = useState('초급');
  const [previewData, setPreviewData] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [generationStage, setGenerationStage] = useState('');
  const [activityStage, setActivityStage] = useState('질문을 분석하고 있습니다...');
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
  const [copiedMessageId, setCopiedMessageId] = useState(null);
  const [speakingMessageId, setSpeakingMessageId] = useState(null);
  const chatPanelRef = useRef(null);
  const shouldFollowLatestRef = useRef(true);
  const [showLatestButton, setShowLatestButton] = useState(false);
  const { notice, retryAction, clearNotice, showError } = useApiNotice();

  const displayChats = user ? chats : guestChats;
  const displayMessages = user ? messages : guestMessages;
  const lastMessageContent = displayMessages[displayMessages.length - 1]?.content || '';
  const activeToolLabel = tools.find((tool) => tool.id === activeTool)?.label;
  const isStudyTool = studyTools.includes(activeTool);
  // 학습 채팅 공유
  const currentChatKind = isStudyTool ? 'preview' : activeTool === 'mistakes' ? 'mistakes' : 'chat';

  useEffect(() => () => window.speechSynthesis?.cancel(), []);

  useEffect(() => {
    if (!['chat', 'preview', 'quiz'].includes(activeTool) || !chatPanelRef.current) return undefined;
    const frame = window.requestAnimationFrame(() => {
      const panel = chatPanelRef.current;
      if (panel && shouldFollowLatestRef.current) panel.scrollTop = panel.scrollHeight;
    });
    return () => window.cancelAnimationFrame(frame);
  }, [activeTool, displayMessages.length, lastMessageContent, busy]);

  const handleChatScroll = () => {
    const panel = chatPanelRef.current;
    if (!panel) return;
    const nearBottom = panel.scrollHeight - panel.scrollTop - panel.clientHeight < 90;
    shouldFollowLatestRef.current = nearBottom;
    setShowLatestButton(!nearBottom);
  };

  const jumpToLatest = () => {
    const panel = chatPanelRef.current;
    if (!panel) return;
    shouldFollowLatestRef.current = true;
    setShowLatestButton(false);
    panel.scrollTo({ top: panel.scrollHeight, behavior: 'smooth' });
  };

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

  const { closeAuth, submitAuth, logout } = useAuthActions({ authMode, authForm, token, setAuthMode, setAuthForm, setAuthError, setBusy, setToken, setUser, setActiveChatId, setMessages, setChats, setGuestMessages, setQuizSourceChatId });

  const createChat = async (kind = currentChatKind) => {
    if (!user) {
      const guestId = `guest-${Date.now()}`;
      const newChat = { id: guestId, title: '새 채팅', kind, messages: [] };
      setGuestChats((current) => [newChat, ...current]);
      setActiveChatId(guestId);
      setGuestMessages([]);
      return guestId;
    }

    const newChat = await request('/chats', { method: 'POST', body: JSON.stringify({ kind }) }, token);
    setChats((current) => [newChat, ...current]);
    setActiveChatId(newChat.id);
    setMessages([]);
    if (kind === 'chat') setActiveTool('chat');
    return newChat.id;
  };

  const openChat = async (chat) => {
    clearNotice();
    setActiveChatId(chat.id);
    setActiveTool(chat.kind || 'chat');
    if (!user) {
      setGuestMessages(chat.messages || []);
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
      user ? setMessages([]) : setGuestMessages([]);
    }
  };

  const uploadFiles = async (event) => {
    const selected = Array.from(event.target.files || []);
    event.target.value = '';
    if (!selected.length) return;
    if (!user) {
      showError(new Error('자료를 저장하려면 먼저 로그인해 주세요.'));
      return;
    }
    if (!activeChatId || activeTool !== 'review') {
      showError(new Error('자료 파일은 복습방에서만 업로드할 수 있습니다. 먼저 복습방을 만들어 주세요.'));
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

  const deleteDocument = async (document) => {
    if (!window.confirm(`'${document.filename}' 자료를 삭제할까요?`)) return;
    try {
      await request(`/documents/${document.id}`, { method: 'DELETE' }, token);
      setAllDocuments((current) => current.filter((item) => item.id !== document.id));
      if (document.chat_id === activeChatId) setDocuments((current) => current.filter((item) => item.id !== document.id));
    } catch (error) {
      showError(error);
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
    setGenerationStage('문제의 핵심 개념을 고르는 중...');
    setQuizAnswers({});
    setSavedMistakes({});
    setSubjectiveAnswers({});
    setSubjectiveChecked({});
    const stageTimer = window.setTimeout(() => setGenerationStage('선택지와 해설을 구성하는 중...'), 900);
    try {
      const path = quizSourceChatId ? `/chats/${quizSourceChatId}/quiz` : '/tools/quiz';
      setQuizData(await request(path, { method: 'POST', body: JSON.stringify({ topic: quizTopic.trim(), count: 5 }) }, token));
    } catch (error) {
      showError(error, () => generateQuiz({ preventDefault() {} }));
    } finally {
      window.clearTimeout(stageTimer);
      setGenerationStage('');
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
    setSavedMistakes({});
    setSubjectiveAnswers({});
    setSubjectiveChecked({});
    setActiveTool('quiz');
    // 학습 채팅 유지
  };

  const generatePreview = async (event) => {
    event.preventDefault();
    if (!previewTopic.trim() || previewLoading) return;
    clearNotice();
    setPreviewLoading(true);
    setGenerationStage('실무 활용 장면을 정리하는 중...');
    const stageTimer = window.setTimeout(() => setGenerationStage('핵심 개념과 학습 순서를 구성하는 중...'), 900);
    try {
      setPreviewData(await request('/tools/preview', {
        method: 'POST',
        body: JSON.stringify({ topic: previewTopic.trim(), level: previewLevel }),
      }, token));
    } catch (error) {
      showError(error, () => generatePreview({ preventDefault() {} }));
    } finally {
      window.clearTimeout(stageTimer);
      setGenerationStage('');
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
      showError(new Error('로그인 후 오답노트를 사용할 수 있습니다.'));
      return;
    }
    const selectedIndex = quizAnswers[questionIndex];
    if (selectedIndex === undefined || selectedIndex === question.answer_index) return;
    clearNotice();
    try {
      const saved = await request('/mistakes', {
        method: 'POST',
        body: JSON.stringify({
          topic: quizTopic.trim() || quizData?.title || '오늘의 퀴즈',
          question: question.question,
          user_answer: question.options[selectedIndex],
          correct_answer: question.options[question.answer_index],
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

  const sendMessage = async (event, retryContent = null) => {
    event.preventDefault();
    const content = (retryContent ?? message).trim();
    if (!content || busy) return;
    clearNotice();
    // 질문 즉시 표시·진행 상태
    setBusy(true);
    setActivityStage('질문을 분석하고 있습니다...');
    const activityTimer = window.setInterval(() => setActivityStage((current) => current === '질문을 분석하고 있습니다...' ? '관련 내용을 찾고 있습니다...' : current === '관련 내용을 찾고 있습니다...' ? '답변 구조를 만드는 중입니다...' : '답변을 정리하고 있습니다...'), 850);
    shouldFollowLatestRef.current = true;
    setShowLatestButton(false);
    setMessage('');
    let pendingStreamId = null;
    try {
      if (user) {
        const streamId = `stream-${Date.now()}`;
        pendingStreamId = streamId;
        setMessages((current) => [...current, { id: `${streamId}-user`, role: 'user', content }, { id: streamId, role: 'assistant', content: '' }]);
        const chatId = Number.isInteger(activeChatId) ? activeChatId : await createChat();
        // SSE 조각 즉시 출력
        const reply = await streamRequest(`/chats/${chatId}/messages/stream`, { content }, token, (delta) => {
          setMessages((current) => current.map((item) => (item.id === streamId ? { ...item, content: `${item.content || ''}${delta}` } : item)));
        });
        setMessages((current) => [...current.filter((item) => item.id !== streamId && item.id !== `${streamId}-user`), reply.user_message, reply.assistant_message]);
        setChats(await request('/chats', {}, token));
      } else {
        const streamId = `stream-${Date.now()}`;
        pendingStreamId = streamId;
        const hadActiveChat = Boolean(activeChatId);
        const guestId = activeChatId || `guest-${Date.now()}`;
        const nextUser = { id: `${streamId}-user`, role: 'user', content };
        const history = guestMessages
          .filter((item) => !item.isError && ['user', 'assistant'].includes(item.role) && typeof item.content === 'string' && item.content.trim())
          .slice(-20)
          .map(({ role, content: historyContent }) => ({ role, content: historyContent }));
        setActiveChatId(guestId);
        setGuestMessages((current) => [...current, nextUser, { id: streamId, role: 'assistant', content: '' }]);
        const reply = await streamRequest('/guest/message/stream', { content, history, mode: currentChatKind }, null, (delta) => {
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
      setCurrentMessages((current) => [
        ...current.filter((item) => item.id !== pendingStreamId),
        { role: 'assistant', content: `오류가 발생했습니다: ${error.message}`, isError: true },
      ]);
      showError(error, () => sendMessage({ preventDefault() {} }, content));
    } finally {
      setBusy(false);
      window.clearInterval(activityTimer);
      setActivityStage('질문을 분석하고 있습니다...');
    }
  };

  const selectTool = useToolSelection({ activeChatId, isStudyTool, user, chats, guestChats, openChat, setActiveTool, setActiveChatId, setQuizSourceChatId, setMessages, setGuestMessages });

  return (
    <div className="app-shell">
      <AppSidebar tools={tools} utilityTools={utilityTools} activeTool={activeTool} displayChats={displayChats} activeChatId={activeChatId} onSelect={selectTool} onCreateChat={createChat} onOpen={openChat} onRename={renameChat} onDelete={deleteChat} />

      <main className="main-content">
        <AppHeader activeTool={activeTool} activeToolLabel={activeToolLabel} utilityTools={utilityTools} user={user} onSelect={selectTool} onLogout={logout} onLogin={() => { setAuthMode('login'); setAuthError(''); }} />

        <AppNotice notice={notice} retryAction={retryAction} onRetry={() => { const retry = retryAction; clearNotice(); retry(); }} onClear={clearNotice} />

        <div className={`content-area ${activeTool === 'chat' ? 'is-chat' : 'is-tool'} ${['preview', 'review', 'quiz', 'mistakes'].includes(activeTool) ? 'is-contextual-tool' : ''} ${activeTool === 'review' ? 'is-review' : ''}`}>
          <GenerationProgress previewLoading={previewLoading} quizLoading={quizLoading} busy={busy} uploading={uploading} generationStage={generationStage} activityStage={activityStage} />
          <ToolQuickActions type="preview" previewTopic={previewTopic} previewTitle={activeTool === 'preview' ? previewData?.title : ''} documents={[]} onCreateQuiz={openQuizFromTopic} />
          <ToolQuickActions type="review" documents={activeTool === 'review' ? documents : []} activeChatId={activeChatId} onCreateQuiz={openQuizFromTopic} />
          {activeTool === 'preview' && <PreviewCard topic={previewTopic} level={previewLevel} loading={previewLoading} data={previewData} onTopicChange={setPreviewTopic} onLevelChange={setPreviewLevel} onSubmit={generatePreview} />}

          {activeTool === 'materials' && <MaterialsCard user={user} loading={loadingAllDocuments} documents={allDocuments} chats={chats} onOpenChat={openChat} />}

          {activeTool === 'calculator' && <CalculatorCard expression={calculatorExpression} loading={calculatorLoading} result={calculatorResult} onExpressionChange={setCalculatorExpression} onSubmit={calculate} />}

          {activeTool === 'quiz' && <QuizCard topic={quizTopic} loading={quizLoading} generationStage={generationStage} data={quizData} answers={quizAnswers} subjectiveAnswers={subjectiveAnswers} subjectiveChecked={subjectiveChecked} savedMistakes={savedMistakes} user={user} onTopicChange={setQuizTopic} onSubmit={generateQuiz} onAnswer={(index, optionIndex) => setQuizAnswers((current) => ({ ...current, [index]: optionIndex }))} onSubjectiveAnswer={(index, value) => setSubjectiveAnswers((current) => ({ ...current, [index]: value }))} onCheckSubjective={(index) => setSubjectiveChecked((current) => ({ ...current, [index]: true }))} onSaveMistake={saveMistake} />}

          {activeTool === 'review' && <ReviewCard documents={documents} uploading={uploading} onUpload={uploadFiles} codeQuery={codeQuery} searchingCode={searchingCode} onCodeQueryChange={setCodeQuery} onSearchCode={searchCode} codeResults={codeResults} />}

          {activeTool === 'mistakes' && <MistakesCard user={user} loading={loadingMistakes} mistakes={mistakes} onDelete={deleteMistake} />}

          {activeTool === 'materials' && <WebSearchCard query={webQuery} loading={webLoading} data={webData} onQueryChange={setWebQuery} onSubmit={searchWeb} />}

          <div className={['preview', 'review', 'quiz', 'mistakes'].includes(activeTool) ? 'contextual-chat-column' : 'chat-column'}>
          <ChatPanel messages={displayMessages} panelRef={chatPanelRef} onScroll={handleChatScroll} activeTool={activeTool} busy={busy} copiedId={copiedMessageId} speakingId={speakingMessageId} onCopy={copyMessage} onSpeak={speakMessage} showLatest={showLatestButton} onJumpLatest={jumpToLatest} />
          <ChatComposer message={message} busy={busy} activeTool={activeTool} user={user} uploading={uploading} onMessageChange={setMessage} onSubmit={sendMessage} onUpload={uploadFiles} />
          </div>
        </div>
      </main>

      {authMode && <AuthModal mode={authMode} form={authForm} error={authError} busy={busy} onClose={closeAuth} onSubmit={submitAuth} onChange={setAuthForm} onSwitch={() => { setAuthMode(authMode === 'login' ? 'signup' : 'login'); setAuthError(''); }} />}
    </div>
  );
}

export default App;
