// 수식 입력과 서버 계산 결과를 표시하는 계산기 카드
export default function CalculatorCard({ expression, loading, result, onExpressionChange, onSubmit }) {
  return (
    <section className="calculator-card">
      <div className="calculator-heading"><div><strong>계산기</strong><span>수식 계산이 필요할 때 빠르게 사용하세요.</span></div><span className="calculator-badge">AI 비용 없음</span></div>
      <form className="calculator-form" onSubmit={onSubmit}>
        <input value={expression} onChange={(event) => onExpressionChange(event.target.value)} placeholder="예: (25 * 4) / 2 + 10" />
        <button type="submit" disabled={loading}>{loading ? '계산 중...' : '계산'}</button>
      </form>
      <div className="calculator-help">사용 가능: +, -, *, /, //, %, ** 및 괄호</div>
      {result && <div className={`calculator-result ${result.error ? 'has-error' : ''}`}>{result.error ? result.error : <><span>{result.expression}</span><strong>= {result.result}</strong></>}</div>}
    </section>
  );
}
