import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizardNumbers } from "./useWizardNumbers";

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

describe("useWizardNumbers", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  function wrapper({ children }: { children: ReactNode }) {
    return createElement(
      QueryClientProvider,
      { client: queryClient },
      children,
    );
  }

  it("loads locations on mount", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockLocations),
      }),
    );

    const { result } = renderHook(() => useWizardNumbers(), { wrapper });

    await waitFor(() => expect(result.current.locations.length).toBe(2));
    expect(result.current.locations[0].value).toBe("CO");
  });

  it("cascades from location to rate centers", async () => {
    let callIdx = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(() => {
        callIdx++;
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve(callIdx === 1 ? mockLocations : mockRateCenters),
        });
      }),
    );

    const { result } = renderHook(() => useWizardNumbers(), { wrapper });

    await waitFor(() => expect(result.current.locations.length).toBe(2));

    act(() => {
      result.current.setLocation("CO");
    });

    await waitFor(() => expect(result.current.rateCenters.length).toBe(2));
    expect(result.current.rateCenters[0].value).toBe("DENVER");
  });

  it("purchases a number", async () => {
    const purchaseResult = {
      did: "3035551234",
      display_number: "+1 (303) 555-1234",
      monthly_cost: "0.85",
      billing_type: "per_minute",
      phone_id: "phone-uuid",
    };

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const data = (url as string).includes("purchase-number")
          ? purchaseResult
          : mockLocations;
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );

    const { result } = renderHook(() => useWizardNumbers(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingLocations).toBe(false));

    await act(async () => {
      await result.current.purchaseNumber({
        did: "3035551234",
        billingType: "per_minute",
        friendlyName: "Kitchen",
      });
    });

    await waitFor(() =>
      expect(result.current.purchaseResult?.did).toBe("3035551234"),
    );
  });
});
