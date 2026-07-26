// 로그인 사용자의 전체 학습 자료 목록과 복습방 이동 UI
export default function MaterialsCard({ user, loading, documents, chats, onOpenChat }) {
  return (
    <section className="materials-card">
      <div className="materials-heading"><div><strong>자료실</strong><span>복습방에 등록한 수업자료를 한곳에서 확인합니다.</span></div><span className="materials-badge">내 자료</span></div>
      {!user ? <div className="materials-empty">로그인하면 복습 자료가 안전하게 저장되고 자료실에서 다시 확인할 수 있습니다.</div> : loading ? <div className="materials-empty">자료를 불러오는 중...</div> : documents.length === 0 ? <div className="materials-empty">아직 등록한 자료가 없습니다. 복습 메뉴에서 PDF, TXT, MD, PY 파일을 첨부해 보세요.</div> : <div className="materials-list">{documents.map((document) => <article className="material-item" key={document.id}><div className="material-icon">{document.filename.toLowerCase().endsWith('.py') ? 'PY' : document.filename.toLowerCase().endsWith('.pdf') ? 'PDF' : 'TXT'}</div><div className="material-info"><strong>{document.filename}</strong><span>{document.chat_title} · {document.chunk_count}개 검색 단위</span></div><button type="button" onClick={() => { const chat = chats.find((item) => item.id === document.chat_id); if (chat) onOpenChat(chat); }}>복습방 열기</button></article>)}</div>}
    </section>
  );
}
