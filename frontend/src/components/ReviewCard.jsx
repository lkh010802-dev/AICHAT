// 복습 자료 업로드와 Python 코드 검색 UI
export default function ReviewCard({ documents, uploading, onUpload, codeQuery, searchingCode, onCodeQueryChange, onSearchCode, codeResults }) {
  return (
    <section className="documents-card">
      <div><strong>복습 자료</strong><span>{documents.length ? `${documents.length}개 파일이 연결됨` : 'PDF, TXT, MD, PY 파일을 첨부하세요.'}</span></div>
      <label className="documents-upload-button"><input type="file" multiple accept=".pdf,.txt,.md,.py" onChange={onUpload} disabled={uploading} />{uploading ? '처리 중...' : '＋ 자료 첨부'}</label>
      {documents.length > 0 && <div className="document-list">{documents.map((document) => <span key={document.id}>▧ {document.filename}</span>)}</div>}
      {documents.some((document) => document.filename.toLowerCase().endsWith('.py')) && <><form className="code-search-form" onSubmit={onSearchCode}><input value={codeQuery} onChange={(event) => onCodeQueryChange(event.target.value)} placeholder="업로드한 .py 파일에서 검색" /><button type="submit" disabled={searchingCode}>{searchingCode ? '검색 중...' : '코드 검색'}</button></form>{codeResults.length > 0 && <div className="code-results">{codeResults.map((result, index) => <div className="code-result" key={`${result.filename}-${result.line}-${index}`}><strong>{result.filename} · {result.line}번째 줄</strong><pre>{result.snippet}</pre></div>)}</div>}{codeQuery && !searchingCode && codeResults.length === 0 && <div className="code-empty">검색 결과가 없습니다.</div>}</>}
    </section>
  );
}
