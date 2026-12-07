import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../../api/generated/models";
import { mockSelectedPhone } from "../../test/mock-phone-context";
import { TestEditionProvider } from "../../test/edition";
import type {
  AnomalyFlag,
  SnapshotProgress,
  SnapshotReport,
  SnapshotSummary,
} from "../../types/snapshot";
import { Advanced } from "./Advanced";

const mockStart = vi.fn();
const mockReset = vi.fn();
const mockRefetch = vi.fn();
const mockFix = vi.fn();
const mockFixReset = vi.fn();

let hasPhone: boolean | undefined;

let captureState: {
  start: typeof mockStart;
  reset: typeof mockReset;
  progress: SnapshotProgress | null;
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

let savedReports: Record<string, SnapshotReport>;
let reportFails: boolean;

let intervalStatus: {
  data: { current_value: string; needs_fix: boolean } | null;
  isLoading: boolean;
};

let fixState: {
  isPending: boolean;
  isSuccess: boolean;
  error: Error | null;
  data: { detail: string } | null;
};

let healthState: {
  data?: { status: string; database: string; provider: string };
  isLoading: boolean;
  isError: boolean;
};

let balanceState: {
  data?: { current_balance: string };
  isLoading: boolean;
  isError: boolean;
};
const balanceEnabled = vi.fn();

vi.mock("../../hooks/useHasPhone", () => ({
  useHasPhone: () => hasPhone,
}));

vi.mock("../../hooks/useSnapshot", () => ({
  useSnapshot: () => captureState,
}));

vi.mock("../../hooks/useSnapshots", () => ({
  useSnapshots: () => snapshotsState,
  useSnapshotReport: (id: string | null) => ({
    data: id && !reportFails ? (savedReports[id] ?? null) : null,
    isLoading: false,
    isError: Boolean(id) && reportFails,
  }),
}));

vi.mock("../../hooks/useSelectedPhone", () => mockSelectedPhone);

vi.mock("../../hooks/useRemediation", () => ({
  useRegistrationIntervalStatus: () => intervalStatus,
  useFixRegistrationInterval: () => ({
    fix: mockFix,
    reset: mockFixReset,
    ...fixState,
  }),
}));

const adapter = vi.hoisted(() => ({
  data: undefined as Record<string, unknown> | undefined,
  asked: [] as boolean[],
  notStored: false,
  failed: false,
  retry: vi.fn(),
  forget: vi.fn(),
}));
vi.mock("../../hooks/usePhoneSettings", () => ({
  useAdapterSettings: (_did: string, enabled: boolean) => {
    adapter.asked.push(enabled);
    return {
      data: enabled ? adapter.data : undefined,
      isLoading: false,
      notStored: adapter.notStored,
      failed: adapter.failed,
      retry: adapter.retry,
      forget: adapter.forget,
    };
  },
}));

vi.mock("../../hooks/useHealth", () => ({
  useHealth: () => healthState,
}));

vi.mock("../../hooks/useBalance", () => ({
  useBalance: (enabled: boolean) => {
    balanceEnabled(enabled);
    return balanceState;
  },
}));

vi.mock("../../components/SetupPrompt", () => ({
  SetupPrompt: () => <p>Setup prompt</p>,
}));

function flag(overrides: Partial<AnomalyFlag>): AnomalyFlag {
  return {
    id: "flag",
    section: "routing",
    severity: "info",
    title: "A finding",
    detail: "What it means.",
    actionable: false,
    ...overrides,
  };
}

function report(overrides: Partial<SnapshotReport> = {}): SnapshotReport {
  return {
    id: "snap-1",
    created_at: "2026-12-02T15:48:00Z",
    status: "complete",
    did: "5551234567",
    sub_account: "100000_test",
    snapshot_data: {
      did_config: { routing: "account:100000_test", pop: "5" },
      dids: [],
      sub_account_config: { max_expiry: "3600" },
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
    ...overrides,
  };
}

function summary(overrides: Partial<SnapshotSummary> = {}): SnapshotSummary {
  return {
    id: "snap-1",
    created_at: "2026-12-02T15:48:00Z",
    status: "complete",
    did: "5551234567",
    sub_account: "100000_test",
    anomaly_count: 2,
    collection_error_count: 0,
    ...overrides,
  };
}

function renderAdvanced(
  edition: Partial<EditionResponse> = {},
  path = "/settings/help/advanced",
) {
  return render(
    <TestEditionProvider edition={edition}>
      <MemoryRouter initialEntries={[path]}>
        <Advanced />
      </MemoryRouter>
    </TestEditionProvider>,
  );
}

const SHARED: Partial<EditionResponse> = {
  edition: "managed",
  provisioning_strategy: "managed_reseller",
  provider_tenancy: "shared",
};

describe("Advanced", () => {
  beforeEach(() => {
    hasPhone = true;
    captureState = {
      start: mockStart,
      reset: mockReset,
      progress: null,
      report: null,
      error: null,
      isCapturing: false,
    };
    snapshotsState = {
      data: [],
      isLoading: false,
      isError: false,
      refetch: mockRefetch,
    };
    savedReports = {};
    reportFails = false;
    intervalStatus = { data: null, isLoading: false };
    fixState = { isPending: false, isSuccess: false, error: null, data: null };
    healthState = {
      data: { status: "ok", database: "connected", provider: "reachable" },
      isLoading: false,
      isError: false,
    };
    balanceState = {
      data: { current_balance: "12.3400" },
      isLoading: false,
      isError: false,
    };
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("shows the heading, the way back to Help and the run button", () => {
    renderAdvanced();

    expect(
      screen.getByRole("heading", { level: 1, name: "Advanced" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Help and troubleshooting" }),
    ).toHaveAttribute("href", "/settings/help");
    expect(
      screen.getByRole("button", { name: "Run a full diagnostic" }),
    ).toBeInTheDocument();
  });

  it("shows the setup prompt when there is no phone yet", () => {
    hasPhone = false;
    renderAdvanced();

    expect(screen.getByText("Setup prompt")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Run a full diagnostic" }),
    ).not.toBeInTheDocument();
  });

  it("starts a diagnostic for the selected phone", () => {
    renderAdvanced();

    fireEvent.click(
      screen.getByRole("button", { name: "Run a full diagnostic" }),
    );
    expect(mockStart).toHaveBeenCalledWith("5551234567");
  });

  it("links to setup", () => {
    renderAdvanced();

    expect(
      screen.getByRole("link", { name: "Run setup again" }),
    ).toHaveAttribute("href", "/setup");
  });

  describe("while running", () => {
    it("says it is connecting before the first step", () => {
      captureState.isCapturing = true;
      renderAdvanced();

      expect(screen.getByRole("status")).toHaveTextContent(
        "Connecting to the diagnostic service",
      );
      expect(
        screen.queryByRole("button", { name: "Run a full diagnostic" }),
      ).not.toBeInTheDocument();
    });

    it("shows progress in words", () => {
      captureState.isCapturing = true;
      captureState.progress = {
        phase: "call_records",
        message: "Collecting call records...",
        phase_number: 2,
        total_phases: 4,
      };
      renderAdvanced();

      const status = screen.getByRole("status");
      expect(status).toHaveTextContent("step 2 of 4");
      expect(status).toHaveTextContent("Collecting call records...");
      expect(status).toHaveTextContent("Number configurationDone");
      expect(status).toHaveTextContent("Call recordsChecking now");
      expect(status).toHaveTextContent("Call routingWaiting");
    });
  });

  describe("previous diagnostics", () => {
    it("says so when there are none", () => {
      renderAdvanced();

      expect(screen.getByText(/No diagnostics yet/)).toBeInTheDocument();
    });

    it("lists each one with what it found", () => {
      snapshotsState.data = [
        summary(),
        summary({ id: "snap-2", anomaly_count: 0 }),
        summary({
          id: "snap-3",
          anomaly_count: 1,
          collection_error_count: 2,
          status: "failed",
        }),
      ];
      renderAdvanced();

      expect(
        screen.getByRole("button", { name: /2 findings.*5551234567/ }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: /No problems found/ }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", {
          name: /1 finding, 2 sections could not be read.*Failed/,
        }),
      ).toBeInTheDocument();
    });

    it("says when the list could not be loaded", () => {
      snapshotsState = { ...snapshotsState, data: undefined, isError: true };
      renderAdvanced();

      expect(screen.getByRole("alert")).toHaveTextContent(
        "We couldn't load the previous diagnostics.",
      );
    });

    it("opens the one that is chosen", () => {
      snapshotsState.data = [summary()];
      savedReports["snap-1"] = report({
        anomalies: [flag({ title: "Voicemail is on" })],
      });
      renderAdvanced();

      fireEvent.click(screen.getByRole("button", { name: /2 findings/ }));

      expect(screen.getByText("Voicemail is on")).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Run a full diagnostic" }),
      ).not.toBeInTheDocument();
    });

    it("offers the way back when one cannot be opened", () => {
      snapshotsState.data = [summary()];
      reportFails = true;
      renderAdvanced();

      fireEvent.click(screen.getByRole("button", { name: /2 findings/ }));
      expect(screen.getByRole("alert")).toHaveTextContent(
        "We couldn't open that diagnostic.",
      );

      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });

  describe("a finished diagnostic", () => {
    it("says all checks passed when nothing was found", () => {
      captureState.report = report();
      renderAdvanced();

      expect(screen.getByText("All checks passed")).toBeInTheDocument();
      expect(screen.getByText("5551234567")).toBeInTheDocument();
      expect(screen.getByText("100000_test")).toBeInTheDocument();
      expect(screen.getByText("Complete")).toBeInTheDocument();
    });

    it("groups findings by severity, most serious first", () => {
      captureState.report = report({
        anomalies: [
          flag({ id: "a", severity: "info", title: "Voicemail is on" }),
          flag({ id: "b", severity: "warning", title: "No recent calls" }),
          flag({
            id: "c",
            severity: "critical",
            title: "The adapter is not registered",
            detail: "Calls cannot reach the phone.",
            actionable: true,
          }),
        ],
      });
      renderAdvanced();

      const groups = screen.getAllByRole("region");
      expect(groups.map((g) => g.getAttribute("aria-label"))).toEqual([
        "Critical findings",
        "Warning findings",
        "Info findings",
      ]);
      const critical = within(groups[0]);
      expect(
        critical.getByText("The adapter is not registered"),
      ).toBeInTheDocument();
      expect(
        critical.getByText("Calls cannot reach the phone."),
      ).toBeInTheDocument();
      expect(critical.getByText(/You can act on this one/)).toBeInTheDocument();
      expect(
        within(groups[2]).getByText("Voicemail is on"),
      ).toBeInTheDocument();
    });

    it("lists what could not be read", () => {
      captureState.report = report({
        collection_errors: { cdr_all: "The carrier timed out" },
      });
      renderAdvanced();

      expect(screen.getByText("What could not be read")).toBeInTheDocument();
      expect(screen.getByText("cdr_all")).toBeInTheDocument();
      expect(screen.getByText("The carrier timed out")).toBeInTheDocument();
    });

    it("keeps the data panels closed until they are opened", () => {
      captureState.report = report();
      renderAdvanced();

      const panel = screen.getByRole("button", {
        name: /Number configuration/,
      });
      expect(panel).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByText("account:100000_test")).not.toBeInTheDocument();

      fireEvent.click(panel);
      expect(panel).toHaveAttribute("aria-expanded", "true");
      const facts = within(
        screen.getByRole("group", { name: "Number configuration" }),
      );
      expect(facts.getByText("routing")).toBeInTheDocument();
      expect(facts.getByText("account:100000_test")).toBeInTheDocument();

      fireEvent.click(panel);
      expect(screen.queryByText("account:100000_test")).not.toBeInTheDocument();
    });

    it("marks empty panels and leaves out data that was not collected", () => {
      captureState.report = report();
      renderAdvanced();

      expect(
        screen.getByRole("button", { name: /Caller filters.*Empty/ }),
      ).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: /^Registration/ }),
      ).not.toBeInTheDocument();
    });

    it("shows each record of a list panel", () => {
      const base = report();
      captureState.report = report({
        snapshot_data: {
          ...base.snapshot_data,
          time_conditions: [
            { name: "School nights", starthour: "17" },
            { name: "Weekends", starthour: "9" },
          ],
        },
      });
      renderAdvanced();

      fireEvent.click(screen.getByRole("button", { name: /Time conditions/ }));
      const facts = within(
        screen.getByRole("group", { name: "Time conditions" }),
      );
      expect(facts.getByText("Record 2 of 2")).toBeInTheDocument();
      expect(facts.getByText("School nights")).toBeInTheDocument();
      expect(facts.getByText("Weekends")).toBeInTheDocument();
    });

    it("goes back to the list and clears the run", () => {
      captureState.report = report();
      renderAdvanced();

      fireEvent.click(
        screen.getByRole("button", { name: "Back to all diagnostics" }),
      );
      expect(mockReset).toHaveBeenCalled();
      expect(mockRefetch).toHaveBeenCalled();
    });
  });

  describe("when the run fails", () => {
    it("says why and offers to try again", () => {
      captureState.error = "Connection lost during diagnostic capture";
      renderAdvanced();

      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent("The diagnostic did not finish.");
      expect(alert).toHaveTextContent(
        "Connection lost during diagnostic capture",
      );

      fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
      expect(mockStart).toHaveBeenCalledWith("5551234567");
    });
  });

  describe("registration-interval fix", () => {
    const longInterval = () =>
      report({
        anomalies: [
          flag({
            id: "long_registration_interval",
            severity: "warning",
            title: "The adapter signs in less often than it should",
            actionable: true,
          }),
        ],
      });

    it("offers the fix on that finding only", () => {
      captureState.report = report({
        anomalies: [...longInterval().anomalies, flag({ id: "other" })],
      });
      intervalStatus.data = { current_value: "3600", needs_fix: true };
      renderAdvanced();

      expect(
        screen.getAllByRole("button", { name: "Fix this for me" }),
      ).toHaveLength(1);
      expect(
        screen.getByText(/how often the adapter renews its sign-in/),
      ).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: "Fix this for me" }));
      expect(mockFix).toHaveBeenCalledTimes(1);
    });

    it("waits while the live value is checked", () => {
      captureState.report = longInterval();
      intervalStatus = { data: null, isLoading: true };
      renderAdvanced();

      expect(
        screen.getByRole("button", { name: "Checking the current value…" }),
      ).toBeDisabled();
    });

    it("is disabled while the fix runs", () => {
      captureState.report = longInterval();
      fixState.isPending = true;
      renderAdvanced();

      expect(screen.getByRole("button", { name: "Fixing…" })).toBeDisabled();
    });

    it("says so when the value is already right", () => {
      captureState.report = longInterval();
      intervalStatus.data = { current_value: "300", needs_fix: false };
      renderAdvanced();

      expect(screen.getByText("Already fixed")).toBeInTheDocument();
      expect(screen.getByText("300")).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Fix this for me" }),
      ).not.toBeInTheDocument();
    });

    it("points out a value that changed since the diagnostic", () => {
      captureState.report = longInterval();
      intervalStatus.data = { current_value: "1800", needs_fix: true };
      renderAdvanced();

      expect(screen.getByText(/The value changed from/)).toHaveTextContent(
        "The value changed from 3600 to 1800 seconds",
      );
    });

    it("confirms a fix that worked", () => {
      captureState.report = longInterval();
      fixState.isSuccess = true;
      fixState.data = { detail: "Interval changed from 3600 to 300 seconds" };
      renderAdvanced();

      expect(screen.getByText("Fixed")).toBeInTheDocument();
      expect(
        screen.getByText("Interval changed from 3600 to 300 seconds"),
      ).toBeInTheDocument();
    });

    it("explains a fix that failed and retries", () => {
      captureState.report = longInterval();
      fixState.error = new Error("The carrier refused the change.");
      renderAdvanced();

      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent("The fix did not go through.");
      expect(alert).toHaveTextContent("The carrier refused the change.");

      fireEvent.click(
        within(alert).getByRole("button", { name: "Try the fix again" }),
      );
      expect(mockFixReset).toHaveBeenCalled();
      expect(mockFix).toHaveBeenCalled();
    });
  });

  describe("system status", () => {
    it("shows the app server, database and carrier with the balance", () => {
      renderAdvanced();

      expect(screen.getByText("App server")).toBeInTheDocument();
      expect(screen.getByText("Running")).toBeInTheDocument();
      expect(screen.getByText("Database")).toBeInTheDocument();
      expect(screen.getByText("Answering")).toBeInTheDocument();
      expect(screen.getByText("Phone carrier")).toBeInTheDocument();
      expect(screen.getByText("Reachable")).toBeInTheDocument();
      expect(screen.getByText("Carrier balance")).toBeInTheDocument();
      expect(screen.getByText("$12.3400")).toBeInTheDocument();
    });

    it("names the part that is down", () => {
      healthState.data = {
        status: "ok",
        database: "connected",
        provider: "unreachable",
      };
      renderAdvanced();

      expect(screen.getByText("Not reachable")).toBeInTheDocument();
      expect(screen.getByText("Running")).toBeInTheDocument();
    });

    it("says the app server is not answering when health cannot be read", () => {
      healthState = { data: undefined, isLoading: false, isError: true };
      renderAdvanced();

      expect(screen.getByText("Not answering")).toBeInTheDocument();
      expect(screen.getAllByText("Not known")).toHaveLength(2);
    });

    it("leaves the balance out under shared tenancy", () => {
      renderAdvanced(SHARED);

      expect(screen.queryByText("Carrier balance")).not.toBeInTheDocument();
      expect(balanceEnabled).toHaveBeenLastCalledWith(false);
    });
  });

  describe("tenancy-gated run", () => {
    it("is offered under dedicated tenancy", () => {
      renderAdvanced({ provider_tenancy: "dedicated" });

      expect(
        screen.getByRole("button", { name: "Run a full diagnostic" }),
      ).toBeInTheDocument();
    });

    it("is hidden under shared tenancy, with the history still shown", () => {
      renderAdvanced(SHARED);

      expect(
        screen.queryByRole("button", { name: "Run a full diagnostic" }),
      ).not.toBeInTheDocument();
      expect(screen.getByText(/No diagnostics yet/)).toBeInTheDocument();
    });

    it("hides the prompt and the retry under shared tenancy", () => {
      captureState.error = "Not available on this deployment";
      renderAdvanced(
        { provider_tenancy: "shared" },
        "/settings/help/advanced?trigger=true",
      );

      expect(
        screen.queryByText("Run a full diagnostic?"),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Try again" }),
      ).not.toBeInTheDocument();
      expect(
        screen.getByText("Not available on this deployment"),
      ).toBeInTheDocument();
    });

    it("asks before running when opened with ?trigger=true", () => {
      renderAdvanced({}, "/settings/help/advanced?trigger=true");

      expect(screen.getByText("Run a full diagnostic?")).toBeInTheDocument();
      fireEvent.click(
        screen.getByRole("button", { name: "Start the diagnostic" }),
      );
      expect(mockStart).toHaveBeenCalledWith("5551234567");
      expect(
        screen.queryByText("Run a full diagnostic?"),
      ).not.toBeInTheDocument();
    });

    it("lets the prompt be dismissed without running", () => {
      renderAdvanced({}, "/settings/help/advanced?trigger=true");

      fireEvent.click(screen.getByRole("button", { name: "Not now" }));
      expect(mockStart).not.toHaveBeenCalled();
      expect(
        screen.getByRole("button", { name: "Run a full diagnostic" }),
      ).toBeInTheDocument();
    });
  });

  describe("adapter settings", () => {
    const SETTINGS = {
      primary_sip_server: "denver1.example.net",
      sip_user_id: "100000_kitchen",
      authenticate_id: "100000_kitchen",
      authenticate_password: "s3cret-line-pass",
      nat_traversal: "Keep-Alive",
      stun_server: "stun.example.net",
      use_random_sip_port: true,
      use_random_rtp_port: true,
    };

    beforeEach(() => {
      adapter.data = SETTINGS;
      adapter.asked = [];
      adapter.notStored = false;
      adapter.failed = false;
      adapter.retry.mockReset();
      adapter.forget.mockReset();
    });

    it("keeps the settings, and the password, hidden until asked for", async () => {
      renderAdvanced();
      expect(screen.queryByText("s3cret-line-pass")).not.toBeInTheDocument();
      expect(adapter.asked.every((asked) => asked === false)).toBe(true);

      await userEvent.click(
        screen.getByRole("button", { name: "Show adapter settings" }),
      );
      expect(screen.getByText("Primary SIP Server")).toBeInTheDocument();
      expect(screen.getByText("denver1.example.net")).toBeInTheDocument();
      expect(screen.getByText("s3cret-line-pass")).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Copy Authenticate Password" }),
      ).toBeInTheDocument();

      await userEvent.click(
        screen.getByRole("button", { name: "Hide adapter settings" }),
      );
      expect(screen.queryByText("s3cret-line-pass")).not.toBeInTheDocument();
      // Hidden is not enough: the password is dropped from memory too.
      expect(adapter.forget).toHaveBeenCalledOnce();
    });

    it("does not blame setup when the settings fail to load", async () => {
      adapter.data = undefined;
      adapter.failed = true;
      renderAdvanced();
      await userEvent.click(
        screen.getByRole("button", { name: "Show adapter settings" }),
      );
      expect(
        screen.getByText("We couldn't load the adapter settings."),
      ).toBeInTheDocument();
      expect(
        screen.queryByText("No adapter settings are stored for this phone."),
      ).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Try again" }));
      expect(adapter.retry).toHaveBeenCalledOnce();
    });

    it("explains when a phone has no stored settings", async () => {
      adapter.data = undefined;
      adapter.notStored = true;
      renderAdvanced();
      await userEvent.click(
        screen.getByRole("button", { name: "Show adapter settings" }),
      );
      expect(
        screen.getByText("No adapter settings are stored for this phone."),
      ).toBeInTheDocument();
    });
  });
});
