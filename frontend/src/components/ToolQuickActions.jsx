// 예습·복습 결과에서 다음 학습 기능으로 이동하는 빠른 작업 UI
export default function ToolQuickActions({ type, documents, previewTopic, previewTitle, activeChatId, onCreateQuiz }) {
  if (type === 'preview' && previewTitle) {
    return (
      <div className="tool-quick-actions">
        <span>예습 내용을 확인했나요? 바로 퀴즈로 점검해 보세요.</span>
        <button type="button" onClick={() => onCreateQuiz(previewTopic || previewTitle)}>이 주제로 퀴즈 만들기</button>
      </div>
    );
  }

  if (type === 'review' && documents?.length > 0) {
    return (
      <div className="tool-quick-actions">
        <span>연결된 수업자료에서 핵심 내용을 뽑아 퀴즈를 만들어 보세요.</span>
        <button type="button" onClick={() => onCreateQuiz(documents.map((document) => document.filename).join(', ') + ' 핵심 내용', activeChatId)}>자료 기반 퀴즈</button>
      </div>
    );
  }

  return null;
}
