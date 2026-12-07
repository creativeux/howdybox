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
import { ApiError, apiFetch, BASE_URL } from "../api/client";
import { safeReturnTo } from "../utils/returnTo";
import { AuthContext, type AuthUser } from "./auth-context-value";

export type { AuthContextValue, AuthUser } from "./auth-context-value";
export { AuthContext } from "./auth-context-value";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    apiFetch<AuthUser>("/auth/me")
      .then((u) => {
        if (!cancelled) setUser(u);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          return; // Expected: no valid session
        }
        console.error("Failed to load user session:", err);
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
    async (email: string, password: string, next?: string | null) => {
      await apiLoginWithPassword(email, password);
      window.location.href = safeReturnTo(next);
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

  const refreshUser = useCallback(async () => {
    try {
      const u = await apiFetch<AuthUser>("/auth/me");
      setUser(u);
    } catch (err) {
      console.warn("Failed to refresh user profile:", err);
    }
  }, []);

  const logout = useCallback(async () => {
    await apiFetch("/auth/logout", { method: "POST" }).catch((err) => {
      console.error("Logout API call failed:", err);
    });
    try {
      localStorage.removeItem("howdybox:selectedDid");
    } catch (err) {
      console.warn("Could not clear localStorage:", err);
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
      refreshUser,
    }),
    [user, isLoading, login, loginWithPassword, register, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
