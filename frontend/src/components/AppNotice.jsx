// 오류 알림과 재시도·닫기 동작 UI
export default function AppNotice({ notice, retryAction, onRetry, onClear }) {
  if (!notice) return null;
  return <div className="app-notice app-notice-error" role="alert" aria-live="assertive"><span>{notice.message}</span><div className="app-notice-actions">{retryAction && <button type="button" onClick={onRetry}>다시 시도</button>}<button type="button" className="notice-dismiss" onClick={onClear} aria-label="알림 닫기">×</button></div></div>;
}
