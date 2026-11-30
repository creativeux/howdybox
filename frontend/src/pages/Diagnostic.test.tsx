import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import { mockSelectedPhone } from "../test/mock-phone-context";
import type { SnapshotReport, SnapshotSummary } from "../types/snapshot";
import { Diagnostic } from "./Diagnostic";

// --- Mock hooks ---

const mockStart = vi.fn();
const mockReset = vi.fn();
const mockRefetch = vi.fn();

let captureState: {
  start: typeof mockStart;
  reset: typeof mockReset;
  progress: ReturnType<
    typeof import("../hooks/useSnapshot").useSnapshot
  >["progress"];
  report: SnapshotReport | null;
  error: string | null;
  isCapturing: boolean;
};

let snapshotsState: {
  data: SnapshotSummary[] | undefined;
  isLoading: boolean;
  isError: boolean;
  refetch: typeof mockRefetch;
};

vi.mock("../hooks/useSnapshot", () => ({
  useSnapshot: () => captureState,
}));

vi.mock("../hooks/useSnapshots", () => ({
  useSnapshots: () => snapshotsState,
  useSnapshotReport: () => ({ data: null }),
}));

vi.mock("../hooks/useSelectedPhone", () => mockSelectedPhone);

vi.mock("../hooks/useRemediation", () => ({
  useRegistrationIntervalStatus: () => ({ data: null, isLoading: false }),
  useFixRegistrationInterval: () => ({
    fix: vi.fn(),
    isPending: false,
    isSuccess: false,
    error: null,
    data: null,
    reset: vi.fn(),
  }),
}));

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

function renderDiagnostic() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthContext.Provider value={mockAuth}>
        <MemoryRouter>
          <Diagnostic />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Diagnostic", () => {
  beforeEach(() => {
    captureState = {
      start: mockStart,
      reset: mockReset,
      progress: null,
      report: null,
      error: null,
      isCapturing: false,
    };
    snapshotsState = {
      data: undefined,
      isLoading: false,
      isError: false,
      refetch: mockRefetch,
    };
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it('renders heading and "Run Full Diagnostic" button in idle state', () => {
    snapshotsState.data = [];
    renderDiagnostic();

    expect(screen.getByText("Diagnostic")).toBeInTheDocument();
    expect(screen.getByText("Run Full Diagnostic")).toBeInTheDocument();
  });

  it('shows "No snapshots yet" when snapshot list is empty', () => {
    snapshotsState.data = [];
    renderDiagnostic();

    expect(screen.getByText(/No snapshots yet/)).toBeInTheDocument();
  });

  it("shows snapshot history rows when data present", () => {
    snapshotsState.data = [
      {
        id: "snap-1",
        created_at: new Date().toISOString(),
        status: "complete",
        did: "5551234567",
        sub_account: "test_sub",
        anomaly_count: 2,
        collection_error_count: 0,
      },
    ];
    renderDiagnostic();

    expect(screen.getByText("5551234567")).toBeInTheDocument();
    expect(screen.getAllByText("2 flags")).toHaveLength(2);
  });

  it('clicking "Run Full Diagnostic" calls start()', () => {
    snapshotsState.data = [];
    renderDiagnostic();

    fireEvent.click(screen.getByText("Run Full Diagnostic"));
    expect(mockStart).toHaveBeenCalled();
  });

  it("shows progress indicator during capture", () => {
    captureState.isCapturing = true;
    captureState.progress = {
      phase: "did_config",
      message: "Collecting DID configuration...",
      phase_number: 1,
      total_phases: 4,
    };
    renderDiagnostic();

    expect(
      screen.getByText("Collecting DID configuration..."),
    ).toBeInTheDocument();
  });

  it("shows report view after capture completes", () => {
    captureState.report = {
      id: "snap-1",
      created_at: new Date().toISOString(),
      status: "complete",
      did: "5551234567",
      sub_account: "test_sub",
      snapshot_data: {
        did_config: null,
        dids: [],
        sub_account_config: null,
        sub_accounts: [],
        registration: null,
        registrations: [],
        server_info: [],
        cdr_inbound: [],
        cdr_all: [],
        balance: null,
        caller_id_filters: [],
        time_conditions: [],
        ring_groups: [],
        ivrs: [],
        forwardings: [],
        voicemails: [],
        call_huntings: [],
        queues: [],
        disas: [],
        sip_uris: [],
      },
      raw_data: {},
      anomalies: [],
      collection_errors: {},
    };
    renderDiagnostic();

    expect(screen.getByText("Diagnostic Report")).toBeInTheDocument();
    expect(screen.getByText("All checks passed")).toBeInTheDocument();
  });

  it("shows error state with retry button on failure", () => {
    captureState.error = "API exploded";
    renderDiagnostic();

    expect(screen.getByText("API exploded")).toBeInTheDocument();
    expect(screen.getByText("Try again")).toBeInTheDocument();
  });

  it('"Back to diagnostics" resets and returns to idle', () => {
    captureState.report = {
      id: "snap-1",
      created_at: new Date().toISOString(),
      status: "complete",
      did: "5551234567",
      sub_account: "test_sub",
      snapshot_data: {
        did_config: null,
        dids: [],
        sub_account_config: null,
        sub_accounts: [],
        registration: null,
        registrations: [],
        server_info: [],
        cdr_inbound: [],
        cdr_all: [],
        balance: null,
        caller_id_filters: [],
        time_conditions: [],
        ring_groups: [],
        ivrs: [],
        forwardings: [],
        voicemails: [],
        call_huntings: [],
        queues: [],
        disas: [],
        sip_uris: [],
      },
      raw_data: {},
      anomalies: [],
      collection_errors: {},
    };
    renderDiagnostic();

    fireEvent.click(screen.getByText("Back to diagnostics"));
    expect(mockReset).toHaveBeenCalled();
  });
});
