import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NumberStep } from "./NumberStep";

const mockLocations = {
  country: "US",
  locations: [
    { value: "CO", label: "Colorado" },
    { value: "CA", label: "California" },
  ],
};

const mockRateCenters = {
  rate_centers: [
    { value: "DENVER", label: "Denver" },
    { value: "BOULDER", label: "Boulder" },
  ],
};

const mockNumbers = {
  numbers: [
    {
      did: "3035551234",
      display_number: "+1 (303) 555-1234",
      rate_center: "DENVER",
      per_minute_monthly: "0.85",
      per_minute_rate: "0.01",
      flat_monthly: "8.95",
      flat_rate: "0.00",
      setup_fee: "0.00",
      sms_capable: true,
    },
    {
      did: "3035555678",
      display_number: "+1 (303) 555-5678",
      rate_center: "DENVER",
      per_minute_monthly: "0.85",
      per_minute_rate: "0.01",
      flat_monthly: "8.95",
      flat_rate: "0.00",
      setup_fee: "0.00",
      sms_capable: false,
    },
  ],
  total: 2,
};

function renderNumberStep() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <NumberStep />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("NumberStep", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        let data = mockLocations;
        if (url.includes("rate-centers")) {
          data = mockRateCenters as never;
        } else if (url.includes("available-numbers")) {
          data = mockNumbers as never;
        }
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders country toggle with US selected", () => {
    renderNumberStep();
    expect(
      screen.getByRole("button", { name: "United States" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Canada" })).toBeInTheDocument();
  });

  it("renders state selector label", () => {
    renderNumberStep();
    expect(screen.getByLabelText("State")).toBeInTheDocument();
  });

  it("loads locations into the dropdown", async () => {
    renderNumberStep();
    await waitFor(() => {
      expect(screen.getByText("Colorado")).toBeInTheDocument();
    });
    expect(screen.getByText("California")).toBeInTheDocument();
  });

  it("shows rate center dropdown after selecting a state", async () => {
    const user = userEvent.setup();
    renderNumberStep();

    await waitFor(() => {
      expect(screen.getByText("Colorado")).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText("State"), "CO");

    await waitFor(() => {
      expect(screen.getByLabelText("City / Rate Center")).toBeInTheDocument();
    });
  });

  it("switches label to Province when Canada is selected", async () => {
    const user = userEvent.setup();
    renderNumberStep();

    await user.click(screen.getByRole("button", { name: "Canada" }));

    expect(screen.getByLabelText("Province")).toBeInTheDocument();
  });
});
