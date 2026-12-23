type Options = { method?: string; body?: unknown; key?: string; signal?: AbortSignal };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public field?: string) { super(message); }
}

async function request(path: string, options: Options = {}) {
  const headers = new Headers({ 'X-ERP-Client': 'web' });
  const multipart = options.body instanceof FormData;
  if (options.body !== undefined && !multipart) headers.set('Content-Type', 'application/json');
  if (options.key) headers.set('Idempotency-Key', options.key);
  const response = await fetch(`/api/v1${path}`, {
    method: options.method || 'GET', credentials: 'same-origin', headers, signal: options.signal,
    body: options.body === undefined ? undefined : multipart ? options.body as FormData : JSON.stringify(options.body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const error = data.error;
    const message = error?.message || (Array.isArray(data.detail)
      ? data.detail.map((e: { loc: (string | number)[]; msg: string }) => `${e.loc.filter(k => k !== 'body').join('.')}: ${e.msg}`).join('\n')
      : typeof data.detail === 'string' ? data.detail : `HTTP ${response.status}`);
    if (response.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('erp:unauthenticated'));
    throw new ApiError(response.status, error?.code || 'request_failed', message, error?.field);
  }
  return response;
}

export async function api<T = any>(path: string, options: Options = {}): Promise<T> {
  const response = await request(path, options);
  return response.json();
}

export async function download(path: string, filename: string) {
  const response = await request(path);
  const href = URL.createObjectURL(await response.blob());
  const a = document.createElement('a');
  a.href = href; a.download = filename; a.click();
  URL.revokeObjectURL(href);
}
