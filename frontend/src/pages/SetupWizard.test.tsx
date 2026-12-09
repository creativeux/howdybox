import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TestEditionProvider } from "../test/edition";
import type { WizardStatus, WizardStep } from "../types/wizard";
import { SetupDone, SetupWizard } from "./SetupWizard";

let currentStep: WizardStep = "account_connection";
let stepData: Record<string, unknown> = {};

vi.mock("../hooks/useWizard", () => ({
  useWizard: () => ({
    status: {
      session_id: "abc-123",
      path: "full",
      current_step: currentStep,
      phone_id: null,
      step_data: stepData,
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
vi.mock("./wizard/NumberStep", () => ({
  NumberStep: ({ askForName }: { askForName?: boolean }) => (
    <p>Number step{askForName ? " asking for a name" : ""}</p>
  ),
}));
vi.mock("./wizard/TestCallStep", () => ({
  TestCallStep: ({
    onComplete,
  }: {
    onComplete: (result: typeof DONE) => void;
  }) => <button onClick={() => onComplete(DONE)}>Finish setup</button>,
}));
vi.mock("./wizard/CompletionStep", () => ({
  CompletionStep: ({ result }: { result: typeof DONE }) => (
    <p>Ready: {result.display_number}</p>
  ),
}));

const DONE = {
  phone_id: "phone-1",
  did: "3035550142",
  display_number: "(303) 555-0142",
  friendly_name: "Kitchen rotary",
  pop_server: "denver.voip.ms",
  e911_configured: true,
  status: "active",
} as const;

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

describe("SetupWizard — naming the phone", () => {
  beforeEach(() => {
    stepData = {};
    currentStep = "did_purchase";
  });

  it("does not ask again when the line step named the phone", () => {
    stepData = { sub_account: { friendly_name: "" } };
    renderWizard(false);
    expect(screen.getByText("Number step")).toBeInTheDocument();
  });

  it("asks for the name when there is no line step data at all", () => {
    renderWizard(false);
    expect(
      screen.getByText("Number step asking for a name"),
    ).toBeInTheDocument();
  });

  it("asks for the name when the line step did not", () => {
    stepData = { sub_account: { sub_account_name: "100000_phone1234" } };
    renderWizard(false);
    expect(
      screen.getByText("Number step asking for a name"),
    ).toBeInTheDocument();
  });
});

describe("SetupDone", () => {
  function renderSetup(path = "/setup") {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    return render(
      <QueryClientProvider client={queryClient}>
        <TestEditionProvider edition={{}}>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="/" element={<p>Home screen</p>} />
              <Route path="/setup" element={<SetupWizard />} />
              <Route path="/setup/done" element={<SetupDone />} />
            </Routes>
          </MemoryRouter>
        </TestEditionProvider>
      </QueryClientProvider>,
    );
  }

  it("shows the finished phone on its own address after the last step", () => {
    currentStep = "test_call";
    renderSetup();

    fireEvent.click(screen.getByRole("button", { name: "Finish setup" }));

    expect(screen.getByText("Ready: (303) 555-0142")).toBeInTheDocument();
  });

  it("goes Home when opened without finishing setup", () => {
    renderSetup("/setup/done");
    expect(screen.getByText("Home screen")).toBeInTheDocument();
  });
});
