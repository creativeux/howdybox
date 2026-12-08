import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ResetPasswordPage } from "./ResetPasswordPage";

interface Scenario {
  checkOk?: boolean;
  completeStatus?: number;
}

function stub({ checkOk = true, completeStatus = 200 }: Scenario = {}) {
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    const u = String(url);
    if (u.endsWith("/auth/password-reset/check")) {
      return Promise.resolve(
        checkOk
          ? {
              ok: true,
              status: 200,
              json: () => Promise.resolve({ email: "bob@example.com" }),
            }
          : {
              ok: false,
              status: 400,
              json: () =>
                Promise.resolve({
                  detail:
                    "This reset link doesn't work. It may have expired or been used.",
                }),
            },
      );
    }
    if (u.endsWith("/auth/password-reset/complete")) {
      return Promise.resolve({
        ok: completeStatus < 400,
        status: completeStatus,
        json: () =>
          Promise.resolve(
            completeStatus < 400
              ? { expires_in: 3600 }
              : {
                  detail:
                    "This reset link doesn't work. It may have expired or been used.",
                },
          ),
      });
    }
    return Promise.resolve({
      ok: false,
      status: 404,
      json: () => Promise.resolve({}),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderPage(path = "/reset-password#token=tok-123") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <ResetPasswordPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function bodyOf(fetchMock: ReturnType<typeof stub>, path: string): unknown {
  const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith(path));
  return call ? JSON.parse(String(call[1]?.body)) : undefined;
}

describe("ResetPasswordPage", () => {
  const location = window.location;

  beforeEach(() => {
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...location, href: "http://localhost/reset-password" },
    });
  });

  afterEach(() => {
    Object.defineProperty(window, "location", {
      configurable: true,
      value: location,
    });
    vi.restoreAllMocks();
  });

  it("reads the token from the fragment and names the account", async () => {
    const fetchMock = stub();
    renderPage();

    const email = await screen.findByLabelText("Email");
    expect(email).toHaveValue("bob@example.com");
    expect(email).toHaveAttribute("autocomplete", "username");
    expect(email).toHaveAttribute("readonly");
    expect(bodyOf(fetchMock, "/auth/password-reset/check")).toEqual({
      token: "tok-123",
    });

    const pw = screen.getByLabelText("New password");
    expect(pw).toHaveAttribute("id", "new-password");
    expect(pw).toHaveAttribute("name", "new-password");
    expect(pw).toHaveAttribute("autocomplete", "new-password");
  });

  it("sets the password and goes Home", async () => {
    const user = userEvent.setup();
    const fetchMock = stub();
    renderPage();

    await user.type(await screen.findByLabelText("New password"), "fresh-pw-9");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "fresh-pw-9",
    );
    await user.click(screen.getByRole("button", { name: "Save and sign in" }));

    await vi.waitFor(() => expect(window.location.href).toBe("/"));
    expect(bodyOf(fetchMock, "/auth/password-reset/complete")).toEqual({
      token: "tok-123",
      password: "fresh-pw-9",
    });
  });

  it("checks the password the way sign-up does", async () => {
    const user = userEvent.setup();
    const fetchMock = stub();
    renderPage();

    await user.type(await screen.findByLabelText("New password"), "aaaaaaaa");
    await user.type(screen.getByLabelText("Confirm new password"), "aaaaaaaa");
    await user.click(screen.getByRole("button", { name: "Save and sign in" }));
    expect(
      screen.getByText(
        "Password must contain at least 3 different characters.",
      ),
    ).toBeInTheDocument();

    await user.clear(screen.getByLabelText("New password"));
    await user.clear(screen.getByLabelText("Confirm new password"));
    await user.type(screen.getByLabelText("New password"), "fresh-pw-9");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "fresh-pw-8",
    );
    await user.click(screen.getByRole("button", { name: "Save and sign in" }));
    expect(screen.getByText("Passwords do not match.")).toBeInTheDocument();
    expect(bodyOf(fetchMock, "/auth/password-reset/complete")).toBeUndefined();
  });

  it("says when the link doesn't work", async () => {
    stub({ checkOk: false });
    renderPage();
    expect(
      await screen.findByText("This link doesn't work"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Get a new link" }),
    ).toHaveAttribute("href", "/forgot-password");
    expect(screen.queryByLabelText("New password")).toBeNull();
  });

  it("says the link doesn't work when there is no token", async () => {
    const fetchMock = stub();
    renderPage("/reset-password");
    expect(screen.getByText("This link doesn't work")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the server's answer when the link was used meanwhile", async () => {
    const user = userEvent.setup();
    stub({ completeStatus: 400 });
    renderPage();
    await user.type(await screen.findByLabelText("New password"), "fresh-pw-9");
    await user.type(
      screen.getByLabelText("Confirm new password"),
      "fresh-pw-9",
    );
    await user.click(screen.getByRole("button", { name: "Save and sign in" }));
    expect(
      await screen.findByText(
        "This reset link doesn't work. It may have expired or been used.",
      ),
    ).toBeInTheDocument();
  });
});

describe("ResetPasswordPage: the token in the address bar", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/");
  });

  it("is removed once read, and the form still works", async () => {
    const fetchMock = stub();
    window.history.replaceState(null, "", "/reset-password#token=tok-123");
    renderPage();
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/reset-password");
    expect(await screen.findByLabelText("Email")).toHaveValue(
      "bob@example.com",
    );
    expect(bodyOf(fetchMock, "/auth/password-reset/check")).toEqual({
      token: "tok-123",
    });
  });
});
