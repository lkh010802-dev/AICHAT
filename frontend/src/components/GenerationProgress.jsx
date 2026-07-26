// AI 생성·업로드 진행 상태를 표시하는 공통 UI
export default function GenerationProgress({ previewLoading, quizLoading, busy, uploading, generationStage, activityStage }) {
  if (!(previewLoading || quizLoading || busy || uploading)) return null;

  const message = previewLoading || quizLoading
    ? (generationStage || 'AI가 학습 내용을 준비하고 있습니다...')
    : uploading
      ? '자료를 안전하게 처리하고 있습니다...'
      : activityStage;

  return (
    <div className="generation-progress" role="status">
      <span className="send-spinner" aria-hidden="true" />
      {message}
    </div>
  );
}
