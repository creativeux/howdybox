import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import type { EditionResponse } from "../../api/generated/models";
import type { WizardStatus } from "../../types/wizard";
import { TestEditionProvider } from "../../test/edition";
import { TestCallStep } from "./TestCallStep";

const completeWizard = vi.hoisted(() => vi.fn());

vi.mock("../../hooks/useWizard", () => ({
  useWizard: () => ({
    completeWizard,
    isCompleting: false,
  }),
}));

const mockStartPolling = vi.fn();

const registration = vi.hoisted(() => ({ registered: true }));
const ataHook = vi.hoisted(() => ({ calls: [] as unknown[] }));

vi.mock("../../hooks/useWizardATA", () => ({
  useWizardATA: (options?: { enabled?: boolean }) => {
    ataHook.calls.push(options);
    // As if cached: the step must not show it either way.
    return {
      config: options?.enabled
        ? {
            primary_sip_server: "denver1.example.net",
            sip_user_id: "100000_kids",
            authenticate_id: "100000_kids",
            authenticate_password: "example-password",
            nat_traversal: "Keep-Alive",
            stun_server: "stun.example.net",
            use_random_sip_port: true,
            use_random_rtp_port: true,
          }
        : undefined,
      isLoading: false,
      error: null,
    };
  },
}));

vi.mock("../../hooks/useWizardRegistration", () => ({
  useWizardRegistration: () => ({
    registrationStatus: {
      registered: registration.registered,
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
  onComplete: () => void = () => {},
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
            onComplete={onComplete}
          />
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

describe("TestCallStep", () => {
  beforeEach(() => {
    mockStartPolling.mockClear();
    completeWizard.mockReset().mockResolvedValue({});
    registration.registered = true;
    ataHook.calls = [];
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows registration status section", () => {
    renderTestCallStep();
    expect(screen.getByText("Your phone is connected")).toBeInTheDocument();
  });

  it("says when setup could not be finished, and lets you try again", async () => {
    const onComplete = vi.fn();
    completeWizard.mockRejectedValueOnce(new Error("502"));
    renderTestCallStep({}, {}, onComplete);
    for (let i = 0; i < 3; i++) {
      const yes = screen.getAllByRole("button", { name: /^yes/i });
      await userEvent.click(yes[yes.length - 1]);
    }
    const finish = screen.getByRole("button", { name: "Finish setup" });

    await userEvent.click(finish);
    expect(screen.getByText("We couldn't finish setup")).toBeInTheDocument();
    expect(onComplete).not.toHaveBeenCalled();

    await userEvent.click(finish);
    expect(onComplete).toHaveBeenCalledOnce();
    expect(
      screen.queryByText("We couldn't finish setup"),
    ).not.toBeInTheDocument();
  });

  it.each([
    ["dedicated", true],
    ["shared", false],
  ] as const)(
    "on a %s carrier account, says why: %s",
    async (tenancy, shown) => {
      completeWizard.mockRejectedValue(
        new ApiError(401, "Check your password.", "Check your password."),
      );
      renderTestCallStep({}, { provider_tenancy: tenancy });
      for (let i = 0; i < 3; i++) {
        const yes = screen.getAllByRole("button", { name: /^yes/i });
        await userEvent.click(yes[yes.length - 1]);
      }
      await userEvent.click(
        screen.getByRole("button", { name: "Finish setup" }),
      );
      expect(screen.getByText("We couldn't finish setup")).toBeInTheDocument();
      expect(screen.queryByText(/Check your password/) !== null).toBe(shown);
      expect(screen.queryByText(/may be slow/) !== null).toBe(!shown);
    },
  );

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

  it("offers the adapter settings while waiting, by default", () => {
    registration.registered = false;
    renderTestCallStep();
    expect(
      screen.getByRole("button", { name: "Check the adapter settings" }),
    ).toBeInTheDocument();
  });

  it("neither fetches nor offers them where the deployment manages them", async () => {
    registration.registered = false;
    const edition = {
      provider_tenancy: "shared",
      line_credentials_managed: true,
    } as const;
    const view = renderTestCallStep({}, edition);
    expect(
      screen.queryByRole("button", { name: "Check the adapter settings" }),
    ).not.toBeInTheDocument();
    expect(ataHook.calls).toEqual(
      ataHook.calls.map(() => ({ enabled: false })),
    );

    view.unmount();
    registration.registered = true;
    renderTestCallStep({}, edition);
    await userEvent.click(screen.getAllByRole("button", { name: "Yes" })[0]);
    await userEvent.click(screen.getAllByRole("button", { name: "No" })[1]);
    expect(screen.getByText(/Unplug the adapter's power/)).toBeInTheDocument();
    expect(screen.queryByText(/STUN/)).not.toBeInTheDocument();
  });

  it("never sends the user to a provider portal under shared tenancy", async () => {
    renderTestCallStep({}, { provider_tenancy: "shared" });
    await answerNoToIncoming();
    expect(screen.getByText(/check that the yellow wire/)).toBeInTheDocument();
    expect(screen.queryByText(/DID routing/)).not.toBeInTheDocument();
  });

  it("names the number bought in this setup", async () => {
    const user = userEvent.setup();
    renderTestCallStep({ step_data: { did_purchase: { did: "3035551234" } } });
    await user.click(screen.getAllByRole("button", { name: "Yes" })[0]);
    await user.click(screen.getAllByRole("button", { name: "Yes" })[1]);
    expect(screen.getByText(/Call \(303\) 555-1234/)).toBeInTheDocument();
  });
});
