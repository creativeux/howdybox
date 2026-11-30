import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WIZARD_STATUS_POLL_MS } from "../../hooks/useWizard";
import type { WizardStatus, WizardStep } from "../../types/wizard";
import { ExternalProvisioningStep } from "./ExternalProvisioningStep";

function status(step: WizardStep): WizardStatus {
  return {
    session_id: "abc-123",
    path: "full",
    current_step: step,
    phone_id: null,
    step_data: {},
    account_connected: step !== "account_connection",
    account_username: null,
    existing_phones: [],
  };
}

function ok(body: unknown) {
  return { ok: true, status: 200, json: () => Promise.resolve(body) };
}

function renderStep() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ExternalProvisioningStep />
    </QueryClientProvider>,
  );
}

/**
 * Let pending fetches settle under fake timers. TanStack Query batches
 * notifications on a 0 ms timer, so run a few short timer rounds.
 */
async function flush() {
  for (let i = 0; i < 5; i += 1) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
  }
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("ExternalProvisioningStep", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("shows neutral copy and no credentials form", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(ok(status("account_connection"))),
    );
    renderStep();
    await flush();

    expect(screen.getByText(/provisioned automatically/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByText(/VoIP\.ms/)).not.toBeInTheDocument();
  });

  it("polls wizard status until the step advances, then stops", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(ok(status("account_connection")))
      .mockResolvedValueOnce(ok(status("account_connection")))
      .mockResolvedValue(ok(status("hardware_guide")));
    vi.stubGlobal("fetch", fetchMock);

    renderStep();
    await flush();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/wizard/status"),
      expect.anything(),
    );

    await advance(WIZARD_STATUS_POLL_MS);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/provisioned automatically/)).toBeInTheDocument();

    await advance(WIZARD_STATUS_POLL_MS);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await flush();
    expect(
      screen.getByText("Your phone service is ready."),
    ).toBeInTheDocument();

    // Advanced: no further polling.
    await advance(WIZARD_STATUS_POLL_MS * 3);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("does not poll faster than the interval", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(ok(status("account_connection")));
    vi.stubGlobal("fetch", fetchMock);

    renderStep();
    await flush();
    await advance(WIZARD_STATUS_POLL_MS - 10);

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
