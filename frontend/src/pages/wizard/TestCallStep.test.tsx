import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../../api/generated/models";
import type { WizardStatus } from "../../types/wizard";
import { TestEditionProvider } from "../../test/edition";
import { TestCallStep } from "./TestCallStep";

vi.mock("../../hooks/useWizard", () => ({
  useWizard: () => ({
    completeWizard: vi.fn().mockResolvedValue({}),
    isCompleting: false,
  }),
}));

const mockStartPolling = vi.fn();

vi.mock("../../hooks/useWizardRegistration", () => ({
  useWizardRegistration: () => ({
    registrationStatus: {
      registered: true,
      server: "atlanta1.voip.ms",
      register_ip: "1.2.3.4",
    },
    isPolling: false,
    startPolling: mockStartPolling,
    stopPolling: vi.fn(),
  }),
}));

const baseStatus: WizardStatus = {
  session_id: "abc-123",
  path: "full",
  current_step: "test_call",
  phone_id: "phone-uuid",
  step_data: { did: "3035551234" },
  account_connected: true,
  account_username: "test@example.com",
  existing_phones: [],
};

function renderTestCallStep(
  statusOverrides: Partial<WizardStatus> = {},
  edition: Partial<EditionResponse> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestEditionProvider edition={edition}>
        <MemoryRouter>
          <TestCallStep
            status={{ ...baseStatus, ...statusOverrides }}
            onComplete={() => {}}
          />
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

describe("TestCallStep", () => {
  beforeEach(() => {
    mockStartPolling.mockClear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows registration status section", () => {
    renderTestCallStep();
    expect(screen.getByText("Your phone is connected")).toBeInTheDocument();
  });

  it("calls startPolling on mount", () => {
    renderTestCallStep();
    expect(mockStartPolling).toHaveBeenCalled();
  });

  it("shows connected status when registered", () => {
    renderTestCallStep();
    expect(
      screen.getByText(/Carrier server: atlanta1\.voip\.ms/),
    ).toBeInTheDocument();
  });

  it("shows dial tone test when registered", () => {
    renderTestCallStep();
    expect(
      screen.getByText(/Pick up the phone\. Do you hear a dial tone\?/),
    ).toBeInTheDocument();
  });

  it("reveals echo test after answering yes to dial tone", async () => {
    const user = userEvent.setup();
    renderTestCallStep();

    const yesButtons = screen.getAllByRole("button", { name: "Yes" });
    await user.click(yesButtons[0]);

    expect(
      screen.getByText(/Dial 4443\. Do you hear your voice echoed back\?/),
    ).toBeInTheDocument();
  });

  it("shows troubleshooting when answering no", async () => {
    const user = userEvent.setup();
    renderTestCallStep();

    const noButtons = screen.getAllByRole("button", { name: "No" });
    await user.click(noButtons[0]);

    expect(
      screen.getByText(/Check that your phone is plugged into/),
    ).toBeInTheDocument();
  });

  it("shows celebration and Finish setup when all tests pass", async () => {
    const user = userEvent.setup();
    renderTestCallStep();

    // Answer yes to dial tone
    const yesButtons1 = screen.getAllByRole("button", { name: "Yes" });
    await user.click(yesButtons1[0]);

    // Answer yes to echo test
    const yesButtons2 = screen.getAllByRole("button", { name: "Yes" });
    await user.click(yesButtons2[1]);

    // Answer yes to incoming call
    const yesButtons3 = screen.getAllByRole("button", { name: "Yes" });
    await user.click(yesButtons3[2]);

    expect(screen.getByText("Your phone is ready")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Finish setup" }),
    ).toBeInTheDocument();
  });

  async function answerNoToIncoming() {
    const user = userEvent.setup();
    await user.click(screen.getAllByRole("button", { name: "Yes" })[0]);
    await user.click(screen.getAllByRole("button", { name: "Yes" })[1]);
    await user.click(screen.getAllByRole("button", { name: "No" })[2]);
  }

  it("points to provider DID routing under dedicated tenancy", async () => {
    renderTestCallStep({}, { provider_tenancy: "dedicated" });
    await answerNoToIncoming();
    expect(
      screen.getByText(/routing in VoIP\.ms \(DID routing\)/),
    ).toBeInTheDocument();
  });

  it("does not name the carrier's server under shared tenancy", () => {
    renderTestCallStep({}, { provider_tenancy: "shared" });
    expect(screen.getByText("Your phone is connected")).toBeInTheDocument();
    expect(screen.queryByText(/Carrier server/)).not.toBeInTheDocument();
    expect(screen.queryByText(/voip\.ms/i)).not.toBeInTheDocument();
  });

  it("never sends the user to a provider portal under shared tenancy", async () => {
    renderTestCallStep({}, { provider_tenancy: "shared" });
    await answerNoToIncoming();
    expect(screen.getByText(/check that the yellow wire/)).toBeInTheDocument();
    expect(screen.queryByText(/DID routing/)).not.toBeInTheDocument();
  });
});
