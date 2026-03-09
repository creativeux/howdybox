import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { PhoneProvider } from "../contexts/PhoneContext";
import { Dashboard } from "./Dashboard";

const mockAuth: AuthContextValue = {
  user: {
    id: "1",
    email: "a@b.com",
    name: "A",
    avatar_url: "",
    role: "owner",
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

const mockCallLogResponse = {
  calls: [
    {
      id: "abc123",
      date: "2026-03-04T14:32:00",
      direction: "incoming",
      phone_number: "5551234567",
      caller_id: "JOHN SMITH",
      contact_name: null,
      disposition: "answered",
      duration_seconds: 154,
      duration_display: "2m 34s",
    },
  ],
  total: 1,
  stats: {
    total_calls: 1,
    incoming_calls: 1,
    outgoing_calls: 0,
    missed_calls: 0,
    total_talk_seconds: 154,
    total_talk_display: "2m 34s",
    top_callers: [],
  },
};

function renderDashboard() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthContext.Provider value={mockAuth}>
        <MemoryRouter>
          <PhoneProvider>
            <Dashboard />
          </PhoneProvider>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Dashboard", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockCallLogResponse),
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the heading", () => {
    renderDashboard();
    expect(screen.getByText("Dashboard")).toBeInTheDocument();
  });

  it("renders the Phone Status card", () => {
    renderDashboard();
    expect(screen.getByText("Phone Status")).toBeInTheDocument();
  });

  it("renders the Recent Calls card", () => {
    renderDashboard();
    expect(screen.getByText("Recent Calls")).toBeInTheDocument();
  });
});
