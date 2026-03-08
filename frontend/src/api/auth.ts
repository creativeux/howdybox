import { apiFetch } from "./client";

/**
 * Exchange an auth code for a session cookie.
 * Called from the AuthCallbackPage after OAuth redirect.
 */
export async function exchangeCodeForToken(code: string): Promise<void> {
  await apiFetch("/auth/token", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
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
  await apiFetch("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function registerWithPassword(
  email: string,
  password: string,
  name: string,
): Promise<void> {
  await apiFetch("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, name }),
  });
}
