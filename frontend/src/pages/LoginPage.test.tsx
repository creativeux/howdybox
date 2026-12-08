import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AuthConfigResponse } from "../api/generated/models";
import { LoginPage } from "./LoginPage";

const auth = vi.hoisted(() => ({
  login: vi.fn(),
  loginWithPassword: vi.fn(),
}));

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => auth,
}));

function stubConfig(config: AuthConfigResponse | "error" | "hang") {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(() => {
      if (config === "hang") return new Promise(() => {});
      if (config === "error") {
        return Promise.resolve({
          ok: false,
          status: 500,
          json: () => Promise.resolve({ detail: "boom" }),
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(config),
      });
    }),
  );
}

let lastQueryClient: QueryClient;

function renderLogin(path = "/login") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  lastQueryClient = queryClient;
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <LoginPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const config = (registration_open: boolean): AuthConfigResponse => ({
  password_auth_enabled: true,
  oauth_providers: [],
  registration_open,
});

describe("LoginPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("offers sign-up when registration is open", async () => {
    stubConfig(config(true));
    renderLogin();
    const link = await screen.findByRole("link", { name: "Sign up" });
    expect(link).toHaveAttribute("href", "/register");
    expect(screen.queryByText("Invited? Create your account")).toBeNull();
  });

  it("offers the invited prompt when registration is closed", async () => {
    stubConfig(config(false));
    renderLogin();
    const link = await screen.findByRole("link", {
      name: "Invited? Create your account",
    });
    expect(link).toHaveAttribute("href", "/register");
    expect(screen.queryByRole("link", { name: "Sign up" })).toBeNull();
  });

  it("renders as open while the config is loading", () => {
    stubConfig("hang");
    renderLogin();
    expect(screen.getByRole("link", { name: "Sign up" })).toBeInTheDocument();
  });

  it("renders as open when /auth/config fails", async () => {
    stubConfig("error");
    renderLogin();
    // Wait until the config query has actually failed, then check the page.
    await waitFor(() =>
      expect(lastQueryClient.getQueryState(["authConfig"])?.status).toBe(
        "error",
      ),
    );
    expect(screen.getByRole("link", { name: "Sign up" })).toBeInTheDocument();
    expect(screen.queryByText("Invited? Create your account")).toBeNull();
  });

  it("explains a registration_closed redirect without mentioning email delivery", async () => {
    stubConfig(config(false));
    renderLogin("/login?error=registration_closed");
    const message = await screen.findByText(/Sign-up is by invitation only/);
    expect(message.textContent).toBe(
      "Sign-up is by invitation only. Ask a household member to invite the email address you sign in with, then try again.",
    );
    expect(message.textContent).not.toMatch(/check your email/i);
  });

  it("explains an email_unverified redirect", async () => {
    stubConfig(config(true));
    renderLogin("/login?error=email_unverified");
    expect(
      await screen.findByText(
        "Your Google account's email address isn't verified. Verify it with Google, then try again.",
      ),
    ).toBeTruthy();
  });

  it("goes on to the page that was asked for", async () => {
    stubConfig(config(true));
    renderLogin("/login?next=%2Fcalls");

    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "sam@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "correct-horse-battery-9" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() =>
      expect(auth.loginWithPassword).toHaveBeenCalledWith(
        "sam@example.com",
        "correct-horse-battery-9",
        "/calls",
      ),
    );
  });

  it("keeps the page asked for across a Google sign-in", async () => {
    stubConfig({
      password_auth_enabled: false,
      oauth_providers: ["google"],
      registration_open: true,
    });
    renderLogin("/login?next=%2Fcontrols");

    fireEvent.click(await screen.findByRole("button", { name: /google/i }));

    expect(auth.login).toHaveBeenCalledWith("google");
    expect(sessionStorage.getItem("howdybox.returnTo")).toBe("/controls");
    sessionStorage.clear();
  });

  it("names its fields so password managers can fill them", async () => {
    stubConfig(config(true));
    renderLogin();

    const email = await screen.findByLabelText("Email");
    const password = screen.getByLabelText("Password");
    expect(email).toHaveAttribute("name", "email");
    expect(email).toHaveAttribute("autocomplete", "username");
    expect(password).toHaveAttribute("name", "password");
    expect(password).toHaveAttribute("autocomplete", "current-password");
  });

  it("links to password help", async () => {
    stubConfig(config(true));
    renderLogin();
    expect(
      await screen.findByRole("link", { name: "Forgot password?" }),
    ).toHaveAttribute("href", "/forgot-password");
  });
});
