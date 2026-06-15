import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WizardStatus } from "../../types/wizard";
import { HardwareStep } from "./HardwareStep";

const baseStatus: WizardStatus = {
  session_id: "abc-123",
  path: "full",
  current_step: "hardware_guide",
  phone_id: null,
  step_data: {},
  account_connected: false,
  account_username: null,
  existing_phones: [],
};

function renderHardwareStep() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <HardwareStep />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("HardwareStep", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve(baseStatus),
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders all five section headers", () => {
    renderHardwareStep();
    expect(screen.getByText("1. Equipment Overview")).toBeInTheDocument();
    expect(screen.getByText("2. Network Setup")).toBeInTheDocument();
    expect(screen.getByText("3. Phone Connection")).toBeInTheDocument();
    expect(
      screen.getByText("4. Wiring Guide (Rotary Phones)"),
    ).toBeInTheDocument();
    expect(screen.getByText("5. Power On")).toBeInTheDocument();
  });

  it("shows the first section content open by default", () => {
    renderHardwareStep();
    expect(screen.getByText(/You'll need:/)).toBeInTheDocument();
  });

  it("does not show other sections' content by default", () => {
    renderHardwareStep();
    expect(
      screen.queryByText(/Connect the HT801 to your router/),
    ).not.toBeInTheDocument();
  });

  it("opens a section when its header is clicked", async () => {
    const user = userEvent.setup();
    renderHardwareStep();

    await user.click(screen.getByText("2. Network Setup"));

    expect(
      screen.getByText(/Connect the HT801 to your router/),
    ).toBeInTheDocument();
  });

  it("collapses the open section when its header is clicked again", async () => {
    const user = userEvent.setup();
    renderHardwareStep();

    expect(screen.getByText(/You'll need:/)).toBeInTheDocument();
    await user.click(screen.getByText("1. Equipment Overview"));

    expect(screen.queryByText(/You'll need:/)).not.toBeInTheDocument();
  });

  it("renders both completion buttons", () => {
    renderHardwareStep();
    expect(
      screen.getByRole("button", { name: "I've completed this" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /My hardware is already connected/ }),
    ).toBeInTheDocument();
  });

  it("posts to the hardware-complete endpoint when the primary button is clicked", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.mocked(fetch);
    renderHardwareStep();

    await user.click(
      screen.getByRole("button", { name: "I've completed this" }),
    );

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/wizard/hardware-complete"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("posts to the hardware-complete endpoint via the secondary link button", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.mocked(fetch);
    renderHardwareStep();

    await user.click(
      screen.getByRole("button", { name: /My hardware is already connected/ }),
    );

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/wizard/hardware-complete"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});
