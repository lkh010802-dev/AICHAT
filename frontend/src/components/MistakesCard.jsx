// 저장된 오답 목록과 삭제 기능을 표시하는 오답노트 카드
export default function MistakesCard({ user, loading, mistakes, onDelete }) {
  return (
    <section className="mistakes-card">
      <div className="mistakes-heading"><div><strong>오답노트</strong><span>퀴즈에서 틀린 문제를 모아 다시 확인해 보세요.</span></div><span className="mistakes-badge">로그인 저장</span></div>
      {!user ? <div className="mistake-empty">로그인하면 틀린 문제를 저장하고 복습할 수 있습니다.</div> : loading ? <div className="mistake-empty">오답노트를 불러오는 중...</div> : mistakes.length === 0 ? <div className="mistake-empty">아직 저장된 오답이 없습니다. 퀴즈를 풀고 틀린 문제를 저장해 보세요.</div> : <div className="mistake-list">{mistakes.map((mistake) => <article className="mistake-item" key={mistake.id}><div className="mistake-head"><strong>{mistake.topic}</strong><button type="button" className="mistake-delete" onClick={() => onDelete(mistake.id)}>삭제</button></div><p className="mistake-question">{mistake.question}</p><div className="mistake-answer"><span>내 답: {mistake.user_answer}</span><span>정답: {mistake.correct_answer}</span></div><div className="mistake-explanation">{mistake.explanation}</div></article>)}</div>}
    </section>
  );
}
