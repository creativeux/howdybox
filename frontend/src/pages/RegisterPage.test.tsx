import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { AuthConfigResponse } from "../api/generated/models";
import { RegisterPage } from "./RegisterPage";

const register = vi.fn();

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ register }),
}));

function stubConfig(registration_open: boolean) {
  const config: AuthConfigResponse = {
    password_auth_enabled: true,
    oauth_providers: [],
    registration_open,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve(config),
    }),
  );
}

function renderRegister() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <RegisterPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const NOTICE = /Registration is by invitation only\. Sign up with the email/;

describe("RegisterPage", () => {
  beforeEach(() => {
    register.mockReset();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows no notice and the form when registration is open", async () => {
    stubConfig(true);
    renderRegister();
    expect(
      await screen.findByRole("button", { name: "Create account" }),
    ).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByText(NOTICE)).toBeNull();
  });

  it("shows the notice and keeps the form when registration is closed", async () => {
    stubConfig(false);
    renderRegister();
    expect(await screen.findByText(NOTICE)).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Email")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Create account" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/check your email/i)).toBeNull();
  });

  it("shows a 403 response's detail", async () => {
    const user = userEvent.setup();
    stubConfig(false);
    register.mockRejectedValue(
      new ApiError(403, "Registration is by invitation only"),
    );
    renderRegister();
    await user.type(screen.getByPlaceholderText("Email"), "new@example.com");
    await user.type(screen.getByPlaceholderText("Password"), "pass1234");
    await user.type(
      screen.getByPlaceholderText("Confirm password"),
      "pass1234",
    );
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText("Registration is by invitation only"),
    ).toBeInTheDocument();
  });
});
