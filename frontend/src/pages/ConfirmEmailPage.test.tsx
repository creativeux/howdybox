import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConfirmEmailPage } from "./ConfirmEmailPage";

function stub(ok = true) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok,
    status: ok ? 204 : 400,
    json: () => Promise.resolve(ok ? {} : { detail: "nope" }),
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function Page({ path = "/confirm-email#token=conf-1" }: { path?: string }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false },
          mutations: { retry: false },
        },
      }),
  );
  return (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <ConfirmEmailPage />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function renderPage(path?: string) {
  return render(<Page path={path} />);
}

describe("ConfirmEmailPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/");
  });

  it("confirms as the page opens, once, with the token from the fragment", async () => {
    const fetchMock = stub();
    render(
      <StrictMode>
        <Page />
      </StrictMode>,
    );

    expect(screen.getByText("Confirming your email…")).toBeInTheDocument();
    expect(
      await screen.findByText("Your email is confirmed"),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/auth\/email\/confirm$/);
    expect(JSON.parse(String(init?.body))).toEqual({ token: "conf-1" });
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says when the link doesn't work", async () => {
    stub(false);
    renderPage();
    expect(
      await screen.findByText("This link doesn't work"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("offers to try again when the request fails, not the link", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValue({ ok: true, status: 204 });
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    expect(
      await screen.findByText("We couldn't confirm your email"),
    ).toBeInTheDocument();
    expect(screen.queryByText("This link doesn't work")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText("Your email is confirmed"),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("says the link doesn't work without a token", () => {
    stub();
    renderPage("/confirm-email");
    expect(screen.getByText("This link doesn't work")).toBeInTheDocument();
    expect(screen.queryByText("Confirming your email…")).toBeNull();
  });

  it("removes the token from the address bar once read", async () => {
    stub();
    window.history.replaceState(null, "", "/confirm-email#token=conf-1");
    renderPage();
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/confirm-email");
    // Still used: the page kept the token it read.
    expect(
      await screen.findByText("Your email is confirmed"),
    ).toBeInTheDocument();
  });
});
