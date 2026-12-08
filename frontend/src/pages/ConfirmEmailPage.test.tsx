import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

function renderPage(path = "/confirm-email#token=conf-1") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <ConfirmEmailPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ConfirmEmailPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "", "/");
  });

  it("confirms only when asked, with the token from the fragment", async () => {
    const user = userEvent.setup();
    const fetchMock = stub();
    renderPage();
    expect(fetchMock).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Confirm my email" }));

    expect(
      await screen.findByText("Your email is confirmed"),
    ).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/auth\/email\/confirm$/);
    expect(JSON.parse(String(init?.body))).toEqual({ token: "conf-1" });
  });

  it("says when the link doesn't work", async () => {
    const user = userEvent.setup();
    stub(false);
    renderPage();
    await user.click(screen.getByRole("button", { name: "Confirm my email" }));
    expect(
      await screen.findByText("This link doesn't work"),
    ).toBeInTheDocument();
  });

  it("says the link doesn't work without a token", () => {
    stub();
    renderPage("/confirm-email");
    expect(screen.getByText("This link doesn't work")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirm my email" }),
    ).toBeNull();
  });

  it("removes the token from the address bar once read", () => {
    stub();
    window.history.replaceState(null, "", "/confirm-email#token=conf-1");
    renderPage();
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/confirm-email");
    // Still usable: the page kept the token it read.
    expect(
      screen.getByRole("button", { name: "Confirm my email" }),
    ).toBeInTheDocument();
  });
});
