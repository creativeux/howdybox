import { apiFetch } from "./client";

const TOKEN_KEY = "howdybox:token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function storeToken(token: string) {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // localStorage unavailable
  }
}

export function clearToken() {
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    // localStorage unavailable
  }
}

/**
 * Exchange an auth code for a JWT token and store it.
 * Called from the AuthCallbackPage after OAuth redirect.
 */
export async function exchangeCodeForToken(code: string): Promise<void> {
  const response = await apiFetch<{ access_token: string }>("/auth/token", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
  storeToken(response.access_token);
}

export interface AuthConfig {
  password_auth_enabled: boolean;
  oauth_providers: string[];
}

export async function fetchAuthConfig(): Promise<AuthConfig> {
  return apiFetch<AuthConfig>("/auth/config");
}

export async function loginWithPassword(
  email: string,
  password: string,
): Promise<void> {
  const response = await apiFetch<{ access_token: string }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  storeToken(response.access_token);
}

export async function registerWithPassword(
  email: string,
  password: string,
  name: string,
): Promise<void> {
  const response = await apiFetch<{ access_token: string }>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, name }),
  });
  storeToken(response.access_token);
}
