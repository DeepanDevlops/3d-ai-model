// Browser-side API calls. Requests go to the same origin (/api/...), which Next rewrites to
// the API (next.config.ts), so the session cookie is first-party. Signed upload/download URLs
// point at the API directly; the signature is their only credential.

export type ApiError = { code: string; message: string };
export type ApiResult<T> = { ok: true; status: number; data: T } | { ok: false; status: number; error: ApiError };

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

const UNKNOWN: ApiError = { code: "NETWORK_ERROR", message: "Could not reach the server. Try again." };

export function parseError(status: number, body: unknown): ApiError {
  if (body && typeof body === "object" && "error" in body) {
    const err = (body as { error: unknown }).error;
    if (err && typeof err === "object" && "code" in err && "message" in err) {
      const { code, message } = err as { code: unknown; message: unknown };
      if (typeof code === "string" && typeof message === "string") return { code, message };
    }
  }
  return { code: `HTTP_${status}`, message: "Something went wrong. Try again." };
}

export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown; headers?: Record<string, string> } = {},
  fetchImpl: FetchLike = fetch,
): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetchImpl(path, {
      method: init.method ?? "GET",
      credentials: "same-origin",
      headers: {
        ...(init.body === undefined ? {} : { "Content-Type": "application/json" }),
        ...init.headers,
      },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    return { ok: false, status: 0, error: UNKNOWN };
  }
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (response.ok) return { ok: true, status: response.status, data: body as T };
  return { ok: false, status: response.status, error: parseError(response.status, body) };
}
