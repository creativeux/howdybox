import { render, screen } from "@testing-library/react";
import { createElement } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { ProtectedRoute } from "./ProtectedRoute";

function LoginStub() {
  const { search } = useLocation();
  return <div>Login Page{search}</div>;
}

function renderWithAuth(value: AuthContextValue, path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      {createElement(
        AuthContext.Provider,
        { value },
        <Routes>
          <Route
            path="/*"
            element={
              <ProtectedRoute>
                <div>Protected Content</div>
              </ProtectedRoute>
            }
          />
          <Route path="/login" element={<LoginStub />} />
        </Routes>,
      )}
    </MemoryRouter>,
  );
}

function authValue(overrides: Partial<AuthContextValue>): AuthContextValue {
  return {
    user: null,
    isLoading: false,
    isAuthenticated: false,
    login: () => {},
    loginWithPassword: async () => {},
    register: async () => {},
    logout: () => {},
    refreshUser: async () => {},
    ...overrides,
  };
}

describe("ProtectedRoute", () => {
  it("renders children when authenticated", () => {
    renderWithAuth(
      authValue({
        user: {
          id: "1",
          email: "a@b.com",
          name: "A",
          avatar_url: "",
          role: "owner",
          has_provider_connection: false,
          has_voipms_credentials: false,
        },
        isAuthenticated: true,
      }),
    );
    expect(screen.getByText("Protected Content")).toBeInTheDocument();
    expect(screen.queryByText("Login Page")).not.toBeInTheDocument();
  });

  it("shows a spinner (not a redirect) while auth is loading", () => {
    const { container } = renderWithAuth(authValue({ isLoading: true }));

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
    expect(screen.queryByText("Protected Content")).not.toBeInTheDocument();
    // Still loading — must NOT have navigated to login yet.
    expect(screen.queryByText("Login Page")).not.toBeInTheDocument();
  });

  it("redirects to /login when not authenticated", () => {
    const { container } = renderWithAuth(authValue({ isAuthenticated: false }));

    expect(screen.getByText("Login Page")).toBeInTheDocument();
    expect(screen.queryByText("Protected Content")).not.toBeInTheDocument();
    expect(container.querySelector(".animate-spin")).not.toBeInTheDocument();
  });

  it("names the page asked for, so sign-in can come back to it", () => {
    renderWithAuth(authValue({ isAuthenticated: false }), "/calls?range=30d");

    expect(
      screen.getByText("Login Page?next=%2Fcalls%3Frange%3D30d"),
    ).toBeInTheDocument();
  });
});
