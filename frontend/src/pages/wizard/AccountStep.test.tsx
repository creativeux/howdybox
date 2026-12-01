import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../../api/generated/models";
import { TestEditionProvider } from "../../test/edition";
import type {
  AccountConnectionResponse,
  WizardStatus,
} from "../../types/wizard";
import { AccountStep, type AccountStepProps } from "./AccountStep";

const baseStatus: WizardStatus = {
  session_id: "abc-123",
  path: "full",
  current_step: "account_connection",
  phone_id: null,
  step_data: {},
  account_connected: false,
  account_username: null,
  existing_phones: [],
};

interface UseWizardMock {
  status: WizardStatus | undefined;
  markStepComplete: ReturnType<typeof vi.fn>;
}

interface UseWizardAccountMock {
  serverIp: string | undefined;
  connectAccount: ReturnType<typeof vi.fn>;
  isConnecting: boolean;
  connectionResult: AccountConnectionResponse | undefined;
  connectionError: Error | null;
  resetConnection: ReturnType<typeof vi.fn>;
}

let wizardMock: UseWizardMock;
let accountMock: UseWizardAccountMock;

const mockStepPolling = vi.fn();

vi.mock("../../hooks/useWizard", () => ({
  useWizard: () => wizardMock,
  useWizardStepPolling: (step: string) => mockStepPolling(step),
}));

vi.mock("../../hooks/useWizardAccount", () => ({
  useWizardAccount: () => accountMock,
}));

function renderAccountStep(
  edition: Partial<EditionResponse> = {},
  isLoading = false,
  props: AccountStepProps = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestEditionProvider edition={edition} isLoading={isLoading}>
        <MemoryRouter>
          <AccountStep {...props} />
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

describe("AccountStep", () => {
  beforeEach(() => {
    wizardMock = {
      status: { ...baseStatus },
      markStepComplete: vi.fn().mockResolvedValue(baseStatus),
    };
    accountMock = {
      serverIp: undefined,
      connectAccount: vi.fn().mockResolvedValue(undefined),
      isConnecting: false,
      connectionResult: undefined,
      connectionError: null,
      resetConnection: vi.fn(),
    };
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the connect-account form", () => {
    renderAccountStep();
    expect(
      screen.getByText("Step 2: Connect your account"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("VoIP.ms Email")).toBeInTheDocument();
    expect(screen.getByLabelText("API Password")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Connect Account" }),
    ).toBeInTheDocument();
  });

  it("does not render the server IP block when serverIp is missing", () => {
    renderAccountStep();
    expect(
      screen.queryByText("Step 1: Whitelist this IP in VoIP.ms"),
    ).not.toBeInTheDocument();
  });

  it("renders the server IP block with copy button when serverIp is present", () => {
    accountMock.serverIp = "203.0.113.5";
    renderAccountStep();
    expect(
      screen.getByText("Step 1: Whitelist this IP in VoIP.ms"),
    ).toBeInTheDocument();
    expect(screen.getByText("203.0.113.5")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
  });

  it("disables the submit button until both fields are filled", async () => {
    const user = userEvent.setup();
    renderAccountStep();

    const submit = screen.getByRole("button", { name: "Connect Account" });
    expect(submit).toBeDisabled();

    await user.type(screen.getByLabelText("VoIP.ms Email"), "me@example.com");
    expect(submit).toBeDisabled();

    await user.type(screen.getByLabelText("API Password"), "secret");
    expect(submit).toBeEnabled();
  });

  it("toggles the API password help text", async () => {
    const user = userEvent.setup();
    renderAccountStep();

    expect(
      screen.queryByText(/different from your VoIP\.ms portal login password/),
    ).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "What's an API password?" }),
    );

    expect(
      screen.getByText(/different from your VoIP\.ms portal login password/),
    ).toBeInTheDocument();
  });

  it("calls connectAccount with entered credentials on submit", async () => {
    const user = userEvent.setup();
    renderAccountStep();

    await user.type(screen.getByLabelText("VoIP.ms Email"), "me@example.com");
    await user.type(screen.getByLabelText("API Password"), "secret");
    await user.click(screen.getByRole("button", { name: "Connect Account" }));

    expect(accountMock.resetConnection).toHaveBeenCalled();
    expect(accountMock.connectAccount).toHaveBeenCalledWith({
      username: "me@example.com",
      password: "secret",
    });
  });

  it("shows Connecting... and disables submit while connecting", () => {
    accountMock.isConnecting = true;
    renderAccountStep();
    const submit = screen.getByRole("button", { name: "Connecting..." });
    expect(submit).toBeInTheDocument();
    expect(submit).toBeDisabled();
  });

  it("renders the connection error message", () => {
    accountMock.connectionError = new Error("Invalid credentials");
    renderAccountStep();
    expect(screen.getByText("Invalid credentials")).toBeInTheDocument();
  });

  it("shows success card with balance after a fresh connection", () => {
    accountMock.connectionResult = {
      connected: true,
      balance: "25.00",
      low_balance_warning: false,
      server_ip: "203.0.113.5",
    };
    renderAccountStep();
    expect(screen.getByText("Account Connected")).toBeInTheDocument();
    expect(screen.getByText("$25.00")).toBeInTheDocument();
    expect(
      screen.queryByText(
        "Your balance is low. You'll need at least $5 for setup.",
      ),
    ).not.toBeInTheDocument();
  });

  it("shows low balance warning when flagged", () => {
    accountMock.connectionResult = {
      connected: true,
      balance: "1.00",
      low_balance_warning: true,
      server_ip: "203.0.113.5",
    };
    renderAccountStep();
    expect(screen.getByText(/Your balance is low/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add funds" })).toHaveAttribute(
      "href",
      "https://voip.ms/m/funds.php",
    );
  });

  it("shows the already-connected status from a previous session", () => {
    wizardMock.status = {
      ...baseStatus,
      account_connected: true,
      account_username: "prev@example.com",
    };
    renderAccountStep();
    expect(screen.getByText("VoIP.ms Account Connected")).toBeInTheDocument();
    expect(screen.getByText("prev@example.com")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Use Different Account" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Continue" }),
    ).toBeInTheDocument();
  });

  it("reveals the connect form when Use Different Account is clicked", async () => {
    const user = userEvent.setup();
    wizardMock.status = {
      ...baseStatus,
      account_connected: true,
      account_username: "prev@example.com",
    };
    renderAccountStep();

    await user.click(
      screen.getByRole("button", { name: "Use Different Account" }),
    );

    expect(
      screen.getByText("Step 2: Connect your account"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("VoIP.ms Account Connected"),
    ).not.toBeInTheDocument();
  });

  it("calls markStepComplete when Continue is clicked", async () => {
    const user = userEvent.setup();
    wizardMock.status = {
      ...baseStatus,
      account_connected: true,
      account_username: "prev@example.com",
    };
    renderAccountStep();

    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(wizardMock.markStepComplete).toHaveBeenCalledWith(
      "/api/v1/wizard/connect-account/continue",
    );
  });

  describe("per provisioning strategy", () => {
    beforeEach(() => {
      mockStepPolling.mockReset();
      mockStepPolling.mockReturnValue({
        status: undefined,
        hasAdvanced: false,
        error: null,
      });
    });

    it("renders the credentials form for byo_credentials", () => {
      renderAccountStep({ provisioning_strategy: "byo_credentials" });
      expect(screen.getByLabelText("API Password")).toBeInTheDocument();
      expect(
        screen.queryByText("Setting up your phone service"),
      ).not.toBeInTheDocument();
      expect(mockStepPolling).not.toHaveBeenCalled();
    });

    it("renders ExternalProvisioningStep for any other strategy", () => {
      renderAccountStep({
        edition: "managed",
        provisioning_strategy: "managed_reseller",
        provider_tenancy: "shared",
      });
      expect(
        screen.getByText("Setting up your phone service"),
      ).toBeInTheDocument();
      expect(screen.queryByLabelText("API Password")).not.toBeInTheDocument();
      expect(screen.queryByText(/VoIP\.ms/)).not.toBeInTheDocument();
      expect(mockStepPolling).toHaveBeenCalledWith("account_connection");
    });

    it("renders neither while the edition is loading", () => {
      renderAccountStep({}, true);
      expect(screen.getByLabelText("Loading")).toBeInTheDocument();
      expect(screen.queryByLabelText("API Password")).not.toBeInTheDocument();
      expect(
        screen.queryByText("Setting up your phone service"),
      ).not.toBeInTheDocument();
    });
  });
});

describe("AccountStep — externalProvisioningStep slot (S4)", () => {
  const managed: Partial<EditionResponse> = {
    edition: "managed",
    provisioning_strategy: "external_test",
    provider_tenancy: "shared",
  };

  function CustomStep() {
    return <p>Custom connection step</p>;
  }

  beforeEach(() => {
    wizardMock = {
      status: { ...baseStatus },
      markStepComplete: vi.fn().mockResolvedValue(baseStatus),
    };
    accountMock = {
      serverIp: undefined,
      connectAccount: vi.fn(),
      isConnecting: false,
      connectionResult: undefined,
      connectionError: null,
      resetConnection: vi.fn(),
    };
    mockStepPolling.mockReset();
    mockStepPolling.mockReturnValue({
      status: undefined,
      hasAdvanced: false,
      error: null,
    });
  });

  it("renders the supplied component instead of ExternalProvisioningStep", () => {
    renderAccountStep(managed, false, { externalProvisioningStep: CustomStep });
    expect(screen.getByText("Custom connection step")).toBeInTheDocument();
    expect(
      screen.queryByText("Setting up your phone service"),
    ).not.toBeInTheDocument();
    expect(mockStepPolling).not.toHaveBeenCalled();
  });

  it("still renders ExternalProvisioningStep when nothing is supplied", () => {
    renderAccountStep(managed);
    expect(
      screen.getByText("Setting up your phone service"),
    ).toBeInTheDocument();
  });

  it("keeps the BYO form even when a component is supplied", () => {
    renderAccountStep({ provisioning_strategy: "byo_credentials" }, false, {
      externalProvisioningStep: CustomStep,
    });
    expect(screen.getByLabelText("API Password")).toBeInTheDocument();
    expect(
      screen.queryByText("Custom connection step"),
    ).not.toBeInTheDocument();
  });

  it("keeps the loading placeholder even when a component is supplied", () => {
    renderAccountStep(managed, true, { externalProvisioningStep: CustomStep });
    expect(screen.getByLabelText("Loading")).toBeInTheDocument();
    expect(
      screen.queryByText("Custom connection step"),
    ).not.toBeInTheDocument();
  });
});
