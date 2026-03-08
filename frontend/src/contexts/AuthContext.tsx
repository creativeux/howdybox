import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  loginWithPassword as apiLoginWithPassword,
  registerWithPassword as apiRegister,
} from "../api/auth";
import { apiFetch } from "../api/client";
import { AuthContext, type AuthUser } from "./auth-context-value";

export type { AuthContextValue, AuthUser } from "./auth-context-value";
export { AuthContext } from "./auth-context-value";

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    apiFetch<AuthUser>("/auth/me")
      .then((u) => {
        if (!cancelled) setUser(u);
      })
      .catch(() => {
        // No valid session — stay unauthenticated
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback((provider: "google" | "facebook") => {
    window.location.href = `${BASE_URL}/auth/login/${provider}`;
  }, []);

  const loginWithPassword = useCallback(
    async (email: string, password: string) => {
      await apiLoginWithPassword(email, password);
      window.location.href = "/";
    },
    [],
  );

  const register = useCallback(
    async (email: string, password: string, name: string) => {
      await apiRegister(email, password, name);
      window.location.href = "/";
    },
    [],
  );

  const logout = useCallback(async () => {
    await apiFetch("/auth/logout", { method: "POST" }).catch(() => {
      // Best-effort — clear local state regardless
    });
    try {
      localStorage.removeItem("howdybox:selectedDid");
    } catch {
      // localStorage unavailable
    }
    setUser(null);
    window.location.href = "/login";
  }, []);

  const value = useMemo(
    () => ({
      user,
      isLoading,
      isAuthenticated: user !== null,
      login,
      loginWithPassword,
      register,
      logout,
    }),
    [user, isLoading, login, loginWithPassword, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
