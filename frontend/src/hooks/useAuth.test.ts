import { renderHook } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { describe, expect, it } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { useAuth } from "./useAuth";

function wrapper(value: AuthContextValue) {
  return ({ children }: { children: ReactNode }) =>
    createElement(AuthContext.Provider, { value }, children);
}

const mockValue: AuthContextValue = {
  user: {
    id: "1",
    email: "alice@example.com",
    name: "Alice",
    avatar_url: "",
    role: "owner",
    has_provider_connection: false,
    has_voipms_credentials: false,
  },
  isLoading: false,
  isAuthenticated: true,
  login: () => {},
  loginWithPassword: async () => {},
  register: async () => {},
  logout: () => {},
  refreshUser: async () => {},
};

describe("useAuth", () => {
  it("returns context value when wrapped in AuthProvider", () => {
    const { result } = renderHook(() => useAuth(), {
      wrapper: wrapper(mockValue),
    });
    expect(result.current.isAuthenticated).toBe(true);
    expect(result.current.user?.email).toBe("alice@example.com");
  });

  it("throws when not wrapped in AuthProvider", () => {
    expect(() => {
      renderHook(() => useAuth());
    }).toThrow("useAuth must be used within an AuthProvider");
  });
});
