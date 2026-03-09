import { render, screen } from "@testing-library/react";
import { createElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { ProtectedRoute } from "./ProtectedRoute";

function renderWithAuth(value: AuthContextValue) {
  return render(
    <MemoryRouter>
      {createElement(
        AuthContext.Provider,
        { value },
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>,
      )}
    </MemoryRouter>,
  );
}

describe("ProtectedRoute", () => {
  it("renders children when authenticated", () => {
    renderWithAuth({
      user: {
        id: "1",
        email: "a@b.com",
        name: "A",
        avatar_url: "",
        role: "owner",
        has_voipms_credentials: false,
      },
      isLoading: false,
      isAuthenticated: true,
      login: () => {},
      loginWithPassword: async () => {},
      register: async () => {},
      logout: () => {},
      refreshUser: async () => {},
    });
    expect(screen.getByText("Protected Content")).toBeInTheDocument();
  });

  it("shows spinner when loading", () => {
    renderWithAuth({
      user: null,
      isLoading: true,
      isAuthenticated: false,
      login: () => {},
      loginWithPassword: async () => {},
      register: async () => {},
      logout: () => {},
      refreshUser: async () => {},
    });
    expect(screen.queryByText("Protected Content")).not.toBeInTheDocument();
  });

  it("redirects when not authenticated", () => {
    renderWithAuth({
      user: null,
      isLoading: false,
      isAuthenticated: false,
      login: () => {},
      loginWithPassword: async () => {},
      register: async () => {},
      logout: () => {},
      refreshUser: async () => {},
    });
    expect(screen.queryByText("Protected Content")).not.toBeInTheDocument();
  });
});
