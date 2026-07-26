// 예습·퀴즈 채팅이 비어 있을 때 사용 방법을 안내하는 UI
export default function ContextualChatEmpty({ tool }) {
  const isPreview = tool === 'preview';
  return (
    <div className="contextual-chat-empty">
      <div className="contextual-chat-empty-icon">{isPreview ? '✦' : '✓'}</div>
      <strong>{isPreview ? '예습 내용에서 궁금한 점을 물어보세요' : '퀴즈 문제나 개념을 여기서 질문해 보세요'}</strong>
      <span>{isPreview ? '실무에서 왜 쓰는지, 비슷한 개념과 예시를 쉽게 설명해 드립니다.' : '정답이 왜 맞는지, 틀린 선택지는 왜 아닌지 단계별로 설명해 드립니다.'}</span>
    </div>
  );
}
