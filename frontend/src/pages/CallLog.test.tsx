import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { mockSelectedPhone } from "../test/mock-phone-context";
import { CallLog } from "./CallLog";

const mockAuth: AuthContextValue = {
  user: {
    id: "1",
    email: "a@b.com",
    name: "A",
    avatar_url: "",
    role: "owner",
    has_provider_connection: true,
    has_voipms_credentials: true,
  },
  isLoading: false,
  isAuthenticated: true,
  login: () => {},
  loginWithPassword: async () => {},
  register: async () => {},
  logout: () => {},
  refreshUser: async () => {},
};

vi.mock("../hooks/useSelectedPhone", () => mockSelectedPhone);

const mockResponse = {
  calls: [
    {
      id: "abc123",
      date: "2026-03-04T14:32:00",
      direction: "incoming",
      phone_number: "5551234567",
      caller_id: '"JOHN SMITH" <5551234567>',
      contact_name: null,
      disposition: "answered",
      duration_seconds: 154,
      duration_display: "2m 34s",
    },
    {
      id: "def456",
      date: "2026-03-04T12:00:00",
      direction: "incoming",
      phone_number: "5559876543",
      caller_id: "",
      contact_name: null,
      disposition: "missed",
      duration_seconds: 0,
      duration_display: "0s",
    },
  ],
  total: 2,
  stats: {
    total_calls: 2,
    incoming_calls: 2,
    outgoing_calls: 0,
    missed_calls: 1,
    total_talk_seconds: 154,
    total_talk_display: "2m 34s",
    top_callers: [],
  },
};

function renderCallLog() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthContext.Provider value={mockAuth}>
        <MemoryRouter>
          <CallLog />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe("CallLog", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockResponse),
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders heading", () => {
    renderCallLog();
    expect(screen.getByText("Call Log")).toBeInTheDocument();
  });

  it("renders call list with correct data", async () => {
    renderCallLog();
    expect(await screen.findByText("+1 (555) 123-4567")).toBeInTheDocument();
    expect(screen.getByText("JOHN SMITH")).toBeInTheDocument();
    expect(screen.getByText("Answered")).toBeInTheDocument();
    // "2m 34s" appears in both stats and call list
    expect(screen.getAllByText("2m 34s")).toHaveLength(2);
  });

  it("renders stats cards", async () => {
    renderCallLog();
    await screen.findByText("+1 (555) 123-4567");
    expect(screen.getByText("calls")).toBeInTheDocument();
    expect(screen.getByText("talk time")).toBeInTheDocument();
    expect(screen.getByText("missed")).toBeInTheDocument();
  });

  it("shows empty state when no calls", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () =>
          Promise.resolve({
            calls: [],
            total: 0,
            stats: {
              total_calls: 0,
              incoming_calls: 0,
              outgoing_calls: 0,
              missed_calls: 0,
              total_talk_seconds: 0,
              total_talk_display: "0s",
              top_callers: [],
            },
          }),
      }),
    );

    renderCallLog();
    expect(
      await screen.findByText("No calls found for this period"),
    ).toBeInTheDocument();
  });

  it("shows error state on API failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        json: () => Promise.resolve({ detail: "error" }),
      }),
    );

    renderCallLog();
    expect(
      await screen.findByText("Unable to load call history. Try again."),
    ).toBeInTheDocument();
    expect(screen.getByText("Retry")).toBeInTheDocument();
  });

  it("shows Load more button when calls exceed page size", async () => {
    const manyCalls = Array.from({ length: 30 }, (_, i) => ({
      id: `call-${i}`,
      date: "2026-03-04T14:32:00",
      direction: "incoming",
      phone_number: "5551234567",
      caller_id: "CALLER",
      contact_name: null,
      disposition: "answered",
      duration_seconds: 60,
      duration_display: "1m 0s",
    }));

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () =>
          Promise.resolve({
            calls: manyCalls,
            total: 30,
            stats: mockResponse.stats,
          }),
      }),
    );

    renderCallLog();
    expect(await screen.findByText("Load more")).toBeInTheDocument();
  });

  it("Load more reveals additional calls", async () => {
    const manyCalls = Array.from({ length: 30 }, (_, i) => ({
      id: `call-${i}`,
      date: "2026-03-04T14:32:00",
      direction: "incoming",
      phone_number: `555${String(i).padStart(7, "0")}`,
      caller_id: "CALLER",
      contact_name: null,
      disposition: "answered",
      duration_seconds: 60,
      duration_display: "1m 0s",
    }));

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () =>
          Promise.resolve({
            calls: manyCalls,
            total: 30,
            stats: mockResponse.stats,
          }),
      }),
    );

    renderCallLog();
    const loadMore = await screen.findByText("Load more");
    await userEvent.click(loadMore);
    // After clicking, all 30 calls should be visible and button gone
    expect(screen.queryByText("Load more")).not.toBeInTheDocument();
  });

  it("missed filter tab triggers disposition filter", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockResponse),
    });
    vi.stubGlobal("fetch", fetchMock);

    renderCallLog();
    await screen.findByText("+1 (555) 123-4567");

    const missedBtn = screen.getByRole("button", { name: "Missed" });
    await userEvent.click(missedBtn);

    // Should refetch with disposition param
    const lastCall = fetchMock.mock.calls[fetchMock.mock.calls.length - 1];
    expect(lastCall[0]).toContain("disposition=missed");
  });
});
