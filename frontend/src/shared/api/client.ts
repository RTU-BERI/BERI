export class ApiError extends Error {
  constructor(public code: string, message: string, public status = 0) {super(message);}
}

function csrf() {
  return document.cookie.split('; ').find(value => value.startsWith('csrftoken='))?.split('=')[1];
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  if (!path.startsWith('/api/')) throw new Error('Неверный адрес API');
  const headers: Record<string, string> = {Accept: 'application/json'};
  if (method === 'POST') {
    if (!csrf() || path.startsWith('/api/auth/')) await api('/api/auth/csrf/');
    headers['X-CSRFToken'] = csrf() ?? '';
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(path, {method, headers, body: JSON.stringify(body)});
  if (response.status === 204) return undefined as T;
  if (response.ok) return response.json();
  if ([401, 403].includes(response.status) && !path.startsWith('/api/auth/')) {
    window.dispatchEvent(new Event('beri:session-expired'));
  }
  const data = await response.json().catch(() => ({}));
  const first = Object.values(data ?? {}).find(Array.isArray);
  const message = data?.error?.message ?? data?.detail ?? first?.[0];
  throw new ApiError(data?.error?.code ?? 'error',
    typeof message === 'string' ? message : 'Проверьте данные и повторите запрос.', response.status);
}
