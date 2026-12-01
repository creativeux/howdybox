import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TestEditionProvider } from "../test/edition";
import type { WizardStatus, WizardStep } from "../types/wizard";
import { SetupWizard } from "./SetupWizard";

let currentStep: WizardStep = "account_connection";

vi.mock("../hooks/useWizard", () => ({
  useWizard: () => ({
    status: {
      session_id: "abc-123",
      path: "full",
      current_step: currentStep,
      phone_id: null,
      step_data: {},
      account_connected: false,
      account_username: null,
      existing_phones: [],
    } satisfies WizardStatus,
    isLoading: false,
    error: null,
    startWizard: vi.fn(),
    isStarting: false,
    cancelWizard: vi.fn(),
    isCancelling: false,
    markStepComplete: vi.fn(),
  }),
  useWizardStepPolling: () => ({
    status: undefined,
    hasAdvanced: false,
    error: null,
  }),
}));

// Steps other than the account step are not under test here.
vi.mock("./wizard/HardwareStep", () => ({
  HardwareStep: () => <p>Hardware step</p>,
}));

function CustomStep() {
  return <p>Custom connection step</p>;
}

function renderWizard(withSlot: boolean) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestEditionProvider
        edition={{
          edition: "managed",
          provisioning_strategy: "external_test",
          provider_tenancy: "shared",
        }}
      >
        <MemoryRouter>
          {withSlot ? (
            <SetupWizard externalProvisioningStep={CustomStep} />
          ) : (
            <SetupWizard />
          )}
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

describe("SetupWizard — externalProvisioningStep (S4)", () => {
  beforeEach(() => {
    currentStep = "account_connection";
  });

  it("passes the component through to AccountStep", () => {
    renderWizard(true);
    expect(screen.getByText("Custom connection step")).toBeInTheDocument();
    expect(
      screen.queryByText("Setting up your phone service"),
    ).not.toBeInTheDocument();
  });

  it("renders the default step without a component", () => {
    renderWizard(false);
    expect(
      screen.getByText("Setting up your phone service"),
    ).toBeInTheDocument();
  });

  it("renders the component only at account_connection", () => {
    currentStep = "hardware_guide";
    renderWizard(true);
    expect(screen.getByText("Hardware step")).toBeInTheDocument();
    expect(
      screen.queryByText("Custom connection step"),
    ).not.toBeInTheDocument();
  });
});
