import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AuthConfigResponse } from "../api/generated/models";
import { ForgotPasswordPage } from "./ForgotPasswordPage";

const config = (
  password_reset_email: boolean,
  oauth_providers: string[] = [],
): AuthConfigResponse => ({
  password_auth_enabled: true,
  oauth_providers,
  registration_open: true,
  password_reset_email,
});

function stub(cfg: AuthConfigResponse) {
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    if (String(url).endsWith("/auth/config")) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(cfg),
      });
    }
    // The server's real answer: 202 with no body.
    return Promise.resolve(new Response(null, { status: 202 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/forgot-password"]}>
        <ForgotPasswordPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ForgotPasswordPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("emails a link when this HowdyBox can send email", async () => {
    const user = userEvent.setup();
    const fetchMock = stub(config(true));
    renderPage();

    const email = await screen.findByLabelText("Email");
    expect(email).toHaveAttribute("autocomplete", "username");
    await user.type(email, "alice@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));

    expect(await screen.findByText("Check your email")).toBeInTheDocument();
    expect(screen.getByText(/works for 1 hour/)).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/auth/password-reset/request"),
    );
    expect(call).toBeDefined();
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      email: "alice@example.com",
    });
  });

  it("asks for a family member's link when email is off", async () => {
    const fetchMock = stub(config(false));
    renderPage();

    expect(
      await screen.findByText("Ask someone in your family"),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Email")).toBeNull();
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/password-reset/request"),
      ),
    ).toBe(false);
  });

  it("reminds provider users they have no password", async () => {
    stub(config(false, ["google"]));
    renderPage();
    expect(
      await screen.findByText(/you don't have a HowdyBox password/),
    ).toBeInTheDocument();
  });

  it("links back to sign-in", async () => {
    stub(config(true));
    renderPage();
    expect(
      await screen.findByRole("link", { name: "Back to sign in" }),
    ).toHaveAttribute("href", "/login");
  });
});
