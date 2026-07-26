// 예습 주제 입력과 AI 학습 계획 결과를 표시하는 카드
export default function PreviewCard({ topic, level, loading, data, onTopicChange, onLevelChange, onSubmit }) {
  return (
    <section className="preview-card">
      <div className="preview-heading"><div><strong>예습 도우미</strong><span>배우기 전에 필요한 개념과 학습 순서를 정리해 드립니다.</span></div><span className="preview-badge">AI 학습 설계</span></div>
      <form className="preview-form" onSubmit={onSubmit}>
        <input value={topic} onChange={(event) => onTopicChange(event.target.value)} placeholder="예: 파이썬 객체지향 프로그래밍" />
        <select value={level} onChange={(event) => onLevelChange(event.target.value)}><option>초급</option><option>중급</option><option>고급</option></select>
        <button type="submit" disabled={loading}>{loading ? '정리 중...' : '예습 시작'}</button>
      </form>
      {data && <div className="preview-result"><h2>{data.title}</h2><p className="preview-overview">{data.overview}</p><div className="preview-columns"><div><h3>먼저 알면 좋은 것</h3><ul>{data.prerequisites.map((item) => <li key={item}>{item}</li>)}</ul></div><div><h3>핵심 개념</h3><ul>{data.key_points.map((item) => <li key={item}>{item}</li>)}</ul></div></div><div className="preview-plan"><h3>추천 학습 순서</h3><ol>{data.study_plan.map((item) => <li key={item}>{item}</li>)}</ol></div></div>}
    </section>
  );
}
