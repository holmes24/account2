/** Small fetch wrapper. The server answers errors as {detail: "plain sentence"}; we pass that sentence on unchanged. */
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function plain(detail: unknown, status: number): string {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: turn them into one readable sentence.
    const parts = detail.map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc || []).slice(-1)[0] ?? 'value'}: ${d.msg ?? 'is not valid'}`);
    return 'Please check: ' + parts.join('; ');
  }
  if (status === 401) return 'Please sign in to continue.';
  if (status === 403) return 'Your login does not allow this.';
  if (status >= 500) return 'The server had a problem. Try again; if it keeps happening, restart FieldLedger.';
  return 'Something went wrong. Please try again.';
}

export async function api<T>(path: string, body?: unknown, init: RequestInit = {}): Promise<T> {
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  const res = await fetch('/api/' + path.replace(/^\//, ''), {
    method: body === undefined ? 'GET' : 'POST',
    credentials: 'same-origin',
    headers: body === undefined || isForm ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    ...init,
  });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail = data && typeof data === 'object' && 'detail' in data ? (data as { detail: unknown }).detail : data;
    throw new ApiError(plain(detail, res.status), res.status);
  }
  return data as T;
}

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '' && v !== false) p.set(k, String(v));
  const s = p.toString();
  return s ? '?' + s : '';
}

/** Classic (v1) screen for work the new design does not cover yet. */
export const classic = (page: string) => '/#' + encodeURIComponent(page);
