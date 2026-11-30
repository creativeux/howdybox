import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { TestEditionProvider } from "../test/edition";
import { PhoneProvider } from "../contexts/PhoneContext";
import { Dashboard } from "./Dashboard";

function makeAuth(hasCredentials: boolean): AuthContextValue {
  return {
    user: {
      id: "1",
      email: "a@b.com",
      name: "A",
      avatar_url: "",
      role: "owner",
      has_provider_connection: hasCredentials,
      has_voipms_credentials: hasCredentials,
    },
    isLoading: false,
    isAuthenticated: true,
    login: () => {},
    loginWithPassword: async () => {},
    register: async () => {},
    logout: () => {},
    refreshUser: async () => {},
  };
}

const HEALTHY = {
  status: "ok",
  database: "connected",
  provider: "reachable",
  voipms: "reachable",
};

const mockCallLogResponse = {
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
};

/**
 * Route fetch by URL so each hook (health, balance, call log) gets a
 * correctly-shaped response and the component's real branches are exercised.
 * Pass `health: null` / `balance: null` to make that endpoint fail (ok: false).
 */
function stubFetch(opts: {
  health?: Record<string, unknown> | null;
  balance?: Record<string, unknown> | null;
}) {
  const ok = (body: unknown) =>
    Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
  const fail = () =>
    Promise.resolve({
      ok: false,
      status: 500,
      json: () => Promise.resolve({}),
    });

  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/health")) {
        return opts.health === null ? fail() : ok(opts.health ?? HEALTHY);
      }
      if (url.includes("/api/balance")) {
        return opts.balance === null
          ? fail()
          : ok(opts.balance ?? { current_balance: "12.34" });
      }
      if (url.includes("/account/dids")) {
        return ok([]);
      }
      return ok(mockCallLogResponse);
    }),
  );
}

function renderDashboard(hasCredentials = true) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthContext.Provider value={makeAuth(hasCredentials)}>
        <TestEditionProvider>
          <MemoryRouter>
            <PhoneProvider>
              <Dashboard />
            </PhoneProvider>
          </MemoryRouter>
        </TestEditionProvider>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Dashboard", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the heading", () => {
    stubFetch({});
    renderDashboard();
    expect(screen.getByText("Dashboard")).toBeInTheDocument();
  });

  it("shows the phone cards when the account is connected", () => {
    stubFetch({});
    renderDashboard(true);
    expect(screen.getByText("Phone Status")).toBeInTheDocument();
    expect(screen.getByText("Recent Calls")).toBeInTheDocument();
  });

  it("reports all systems operational when every check is healthy", async () => {
    stubFetch({ health: HEALTHY });
    renderDashboard(true);
    expect(
      await screen.findByText("All systems operational"),
    ).toBeInTheDocument();
  });

  it("reports system issues when a health check is degraded", async () => {
    stubFetch({
      health: {
        status: "ok",
        database: "connected",
        provider: "unavailable",
        voipms: "unavailable",
      },
    });
    renderDashboard(true);
    expect(
      await screen.findByText("System issues detected"),
    ).toBeInTheDocument();
  });

  it("renders the account balance when loaded", async () => {
    stubFetch({ balance: { current_balance: "12.34" } });
    renderDashboard(true);
    expect(await screen.findByText("$12.34")).toBeInTheDocument();
  });

  it("shows a balance-unavailable message when the balance request fails", async () => {
    stubFetch({ balance: null });
    renderDashboard(true);
    expect(await screen.findByText("Balance unavailable")).toBeInTheDocument();
  });

  it("shows the setup prompt instead of cards when no account is connected", () => {
    stubFetch({});
    renderDashboard(false);
    expect(
      screen.getByText("Connect your VoIP.ms account"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Phone Status")).not.toBeInTheDocument();
  });
});
