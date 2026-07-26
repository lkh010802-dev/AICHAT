// API 요청·스트리밍
// API 주소
const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8001';

function formatErrorDetail(detail, fallback) {
  // 오류 문구 정리
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => {
      if (typeof item === 'string') return item;
      if (!item || typeof item !== 'object') return null;
      const location = Array.isArray(item.loc)
        ? item.loc.filter((part) => part !== 'body').join(' > ')
        : '';
      return item.msg ? `${location ? `${location}: ` : ''}${item.msg}` : null;
    }).filter(Boolean);
    if (messages.length) return `입력 내용을 확인해 주세요. ${[...new Set(messages)].join(' / ')}`;
  }
  if (detail && typeof detail === 'object' && typeof detail.message === 'string') return detail.message;
  return fallback;
}

export async function request(path, options = {}, token = null) {
  // 일반 API 요청
  const isMultipart = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers = { ...(options.body && !isMultipart ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new Error('서버에 연결할 수 없습니다. 백엔드가 실행 중인지 확인해 주세요.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(formatErrorDetail(data.detail, '요청을 처리하지 못했습니다.'));
  return data;
}

export async function streamRequest(path, body, token, onDelta) {
  // SSE 스트리밍 요청
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method: 'POST', headers, body: JSON.stringify(body) });
  } catch {
    throw new Error('서버에 연결할 수 없습니다. 백엔드가 실행 중인지 확인해 주세요.');
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(formatErrorDetail(data.detail, '스트리밍 요청을 처리하지 못했습니다.'));
  }
  if (!response.body) throw new Error('브라우저가 스트리밍 응답을 지원하지 않습니다.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let completed = null;
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const events = buffer.split('\n\n');
    buffer = events.pop() || '';
    for (const event of events) {
      const line = event.split('\n').find((item) => item.startsWith('data: '));
      if (!line) continue;
      const data = JSON.parse(line.slice(6));
      if (data.type === 'delta') onDelta(data.content);
      if (data.type === 'error') throw new Error(data.message);
      if (data.type === 'done') completed = data;
    }
    if (done) break;
  }
  if (!completed) throw new Error('AI 스트리밍 응답이 끝나지 않았습니다.');
  return completed;
}
