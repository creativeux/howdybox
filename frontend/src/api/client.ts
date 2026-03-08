import { getToken } from "./auth";

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  status: number;
  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string>),
  };
  const token = getToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail =
      (body as Record<string, unknown>).detail ?? `HTTP ${response.status}`;
    const message =
      typeof detail === "string"
        ? detail
        : (detail as Record<string, unknown>).message
          ? String((detail as Record<string, unknown>).message)
          : JSON.stringify(detail);
    // Redirect to login on auth failure (expired token, etc.)
    if (response.status === 401 && !path.startsWith("/auth/")) {
      localStorage.removeItem("howdybox:token");
      window.location.href = "/login";
    }
    throw new ApiError(response.status, message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}
