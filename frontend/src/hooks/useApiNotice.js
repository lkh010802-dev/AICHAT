// API 알림·재시도 상태
import { useEffect, useState } from 'react';

export function useApiNotice() {
  const [notice, setNotice] = useState(null);
  const [retryAction, setRetryAction] = useState(null);

  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => {
      setNotice(null);
      setRetryAction(null);
    }, 8000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const clearNotice = () => {
    setNotice(null);
    setRetryAction(null);
  };

  const showError = (error, retry = null) => {
    setNotice({ type: 'error', message: error?.message || '요청을 처리하지 못했습니다.' });
    setRetryAction(() => retry);
  };

  return { notice, retryAction, clearNotice, showError };
}
