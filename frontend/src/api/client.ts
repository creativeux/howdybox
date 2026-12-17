export const BASE_URL = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  status: number;
  /**
   * The response body's `detail` as the server sent it (a string, or a list
   * of field errors for a request that broke a field rule). Undefined when
   * the body was not JSON or had no `detail`: the answer did not come from
   * this app's API (a proxy's own error page, say).
   */
  detail?: unknown;
  /** The body's machine-readable `code`, when an extension's API sent one. */
  code?: string;
  constructor(
    status: number,
    message: string,
    detail?: unknown,
    code?: string,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

// Singleton refresh promise — coalesces concurrent refresh attempts so only
// one POST /auth/refresh is in flight at a time.
let refreshPromise: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  if (refreshPromise) return refreshPromise;

  refreshPromise = fetch(`${BASE_URL}/auth/refresh`, {
    method: "POST",
    headers: { "X-Requested-With": "XMLHttpRequest" },
    credentials: "include",
  })
    .then((res) => res.ok)
    .catch(() => false)
    .finally(() => {
      refreshPromise = null;
    });

  return refreshPromise;
}

async function rawFetch(path: string, init?: RequestInit): Promise<Response> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Requested-With": "XMLHttpRequest",
    ...(init?.headers as Record<string, string>),
  };

  return fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
}

export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  let response = await rawFetch(path, init);

  // On 401, attempt a silent token refresh and retry once.
  // Skip refresh for auth endpoints to avoid infinite loops.
  if (response.status === 401 && !path.startsWith("/auth/")) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      response = await rawFetch(path, init);
    }
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const answer = body as Record<string, unknown> | null;
    const sent = answer?.detail;
    const code = answer?.code;
    const detail = sent ?? `HTTP ${response.status}`;
    const message =
      typeof detail === "string"
        ? detail
        : (detail as Record<string, unknown>).message
          ? String((detail as Record<string, unknown>).message)
          : JSON.stringify(detail);
    throw new ApiError(
      response.status,
      message,
      sent ?? undefined,
      typeof code === "string" ? code : undefined,
    );
  }

  // No body: 204, or an empty answer (Content-Length 0).
  if (
    response.status === 204 ||
    response.headers?.get("content-length") === "0"
  ) {
    return undefined as T;
  }
  // A 202 Accepted (the reset and confirmation requests) may have no body at
  // all, so there is no JSON to read: that is not a failure.
  if (response.status === 202) {
    return response.json().catch(() => undefined) as Promise<T>;
  }

  return response.json() as Promise<T>;
}
