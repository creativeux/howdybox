import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { registerWithPassword } from "../api/auth";
import type { AuthConfigResponse } from "../api/generated/models";
import { RegisterPage } from "./RegisterPage";

// The page's register() goes through the real request function, so a 403
// travels the real apiFetch error path.
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ register: registerWithPassword }),
}));

const DETAIL =
  "Sign-up is by invitation only. Use the email address you were invited with.";

function stubFetch(registration_open: boolean) {
  const config: AuthConfigResponse = {
    password_auth_enabled: true,
    oauth_providers: [],
    registration_open,
  };
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (String(url).includes("/auth/register")) {
      return Promise.resolve({
        ok: false,
        status: 403,
        json: () => Promise.resolve({ detail: DETAIL }),
      });
    }
    return Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve(config),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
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

const NOTICE =
  "Sign-up is by invitation only. Use the email address a household member invited.";

describe("RegisterPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows no notice and the form when registration is open", async () => {
    const fetchMock = stubFetch(true);
    renderRegister();
    expect(
      await screen.findByRole("button", { name: "Create account" }),
    ).toBeInTheDocument();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(screen.queryByText(NOTICE)).toBeNull();
  });

  it("shows the notice and keeps the form when registration is closed", async () => {
    stubFetch(false);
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
    const fetchMock = stubFetch(false);
    renderRegister();
    await user.type(screen.getByPlaceholderText("Email"), "new@example.com");
    await user.type(screen.getByPlaceholderText("Password"), "pass1234");
    await user.type(
      screen.getByPlaceholderText("Confirm password"),
      "pass1234",
    );
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText(DETAIL)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/auth/register"),
      expect.objectContaining({ method: "POST" }),
    );
  });
});
