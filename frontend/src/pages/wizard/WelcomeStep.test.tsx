import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WizardStatus } from "../../types/wizard";
import { WelcomeStep } from "./WelcomeStep";

const baseStatus: WizardStatus = {
  session_id: "abc-123",
  path: "full",
  current_step: "welcome",
  phone_id: null,
  step_data: {},
  account_connected: false,
  account_username: null,
  existing_phones: [],
};

function renderWelcomeStep(statusOverrides: Partial<WizardStatus> = {}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <WelcomeStep status={{ ...baseStatus, ...statusOverrides }} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("WelcomeStep", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(baseStatus),
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the two path options", () => {
    renderWelcomeStep();
    expect(screen.getByText("Starting from scratch")).toBeInTheDocument();
    expect(screen.getByText("I already have the hardware")).toBeInTheDocument();
  });

  it("shows full checklist by default", () => {
    renderWelcomeStep();
    expect(
      screen.getByText("Set up the hardware (ATA + phone)"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Connect your VoIP.ms account"),
    ).toBeInTheDocument();
  });

  it("switches to has_hardware checklist on click", async () => {
    const user = userEvent.setup();
    renderWelcomeStep();

    await user.click(screen.getByText("I already have the hardware"));

    expect(
      screen.queryByText("Set up the hardware (ATA + phone)"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("Connect your VoIP.ms account"),
    ).toBeInTheDocument();
  });

  it("shows existing phones notice when phones exist", () => {
    renderWelcomeStep({ existing_phones: ["phone-1", "phone-2"] });
    expect(screen.getByText(/You have 2 phones set up/)).toBeInTheDocument();
  });

  it("does not show phones notice when no existing phones", () => {
    renderWelcomeStep();
    expect(screen.queryByText(/You have/)).not.toBeInTheDocument();
  });

  it("renders the Begin Setup button", () => {
    renderWelcomeStep();
    expect(
      screen.getByRole("button", { name: "Begin Setup" }),
    ).toBeInTheDocument();
  });
});
