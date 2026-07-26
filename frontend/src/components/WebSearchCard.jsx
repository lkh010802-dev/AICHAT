// 최신 자료 웹 검색 입력과 출처 표시 UI
export default function WebSearchCard({ query, loading, data, onQueryChange, onSubmit }) {
  return (
    <section className="web-search-card">
      <div className="web-search-heading"><div><strong>수업자료 웹 검색</strong><span>최신 자료가 필요할 때 웹을 검색하고 출처를 확인합니다.</span></div><span className="web-search-badge">OpenAI Web Search</span></div>
      <form className="web-search-form" onSubmit={onSubmit}><input value={query} onChange={(event) => onQueryChange(event.target.value)} placeholder="예: 2026년 파이썬 최신 문법" /><button type="submit" disabled={loading}>{loading ? '검색 중...' : '웹 검색'}</button></form>
      {data && <div className="web-result"><p>{data.answer}</p>{data.sources?.length > 0 && <div className="web-sources"><strong>출처</strong>{data.sources.map((source) => <a href={source.url} target="_blank" rel="noreferrer" key={source.url}>{source.title}</a>)}</div>}</div>}
    </section>
  );
}
