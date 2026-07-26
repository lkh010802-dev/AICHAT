// 학습 도구 전환과 공유 대화 연결
import { studyTools } from '../config/navigation';

export function useToolSelection({ activeChatId, isStudyTool, user, chats, guestChats, openChat, setActiveTool, setActiveChatId, setQuizSourceChatId, setMessages, setGuestMessages }) {
  return async function selectTool(toolId) {
    const nextIsStudy = studyTools.includes(toolId);
    if (nextIsStudy && isStudyTool && activeChatId) {
      setActiveTool(toolId);
      return;
    }
    if (nextIsStudy) {
      const shared = (user ? chats : guestChats).find((chat) => studyTools.includes(chat.kind));
      if (shared) {
        await openChat({ ...shared, kind: 'preview' });
        setActiveTool(toolId);
        return;
      }
    }
    setActiveTool(toolId);
    if (!nextIsStudy) setActiveChatId(null);
    setQuizSourceChatId(null);
    if (!nextIsStudy) user ? setMessages([]) : setGuestMessages([]);
  };
}
