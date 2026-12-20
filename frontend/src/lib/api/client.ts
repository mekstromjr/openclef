/** Fetch wrapper for the API: cookies always sent, JSON bodies, ApiError on failure. */

/**
 * Tiny fetch wrapper that always sends cookies (so the session cookie
 * propagates) and JSON-encodes bodies. All API calls go through here.
 *
 * Throws ApiError on non-2xx responses. Every API error is
 * `{"detail": "<code>", ...}` (openclef#105): `detail` is the code, and
 * anything more (`retry_after_seconds`, a `message`) is in `body`.
 * Request validation errors carry FastAPI's list in `detail` instead.
 */
export class ApiError extends Error {
  status: number;
  detail: unknown;
  /** The whole JSON error body, or null when there was none. */
  body: Record<string, unknown> | null;
  constructor(status: number, detail: unknown, body: Record<string, unknown> | null = null) {
    super(typeof detail === 'string' ? detail : `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

/** The error body as an object, if it was one. */
export function errorBody(payload: unknown): Record<string, unknown> | null {
  return payload && typeof payload === 'object' && !Array.isArray(payload)
    ? (payload as Record<string, unknown>)
    : null;
}

export interface RequestOptions {
  /** Give up after this long, throwing a TimeoutError. For calls with a
   * fallback (a copy saved on the device): a network that accepts the
   * connection but never answers would otherwise hang for a minute. */
  timeoutMs?: number;
}

async function request<T>(method: string, path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
  const r = await fetch(path, {
    method,
    credentials: 'include',
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal: options.timeoutMs ? AbortSignal.timeout(options.timeoutMs) : undefined
  });
  if (r.status === 204) return undefined as T;
  let payload: unknown;
  try {
    payload = await r.json();
  } catch {
    payload = null;
  }
  if (!r.ok) {
    const detail = (payload as { detail?: unknown })?.detail ?? r.statusText;
    throw new ApiError(r.status, detail, errorBody(payload));
  }
  return payload as T;
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) => request<T>('GET', path, undefined, options),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) => request<T>('POST', path, body, options),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  put: <T>(path: string, body?: unknown, options?: RequestOptions) => request<T>('PUT', path, body, options),
  delete: <T>(path: string, body?: unknown) => request<T>('DELETE', path, body)
};
