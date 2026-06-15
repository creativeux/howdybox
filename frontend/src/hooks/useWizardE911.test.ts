import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizardE911 } from "./useWizardE911";
import { WIZARD_STATUS_KEY } from "./useWizard";

const mockAddressTypes = {
  address_types: [
    { code: "residential", label: "Residential" },
    { code: "business", label: "Business" },
  ],
};

const mockConfigResult = {
  configured: true,
  did: "3035551234",
  address_summary: "123 Main St, Denver, CO",
};

const mockSkipStatus = {
  session_id: "sess-1",
  path: "full",
  current_step: "test_call",
  phone_id: null,
  step_data: {},
  account_connected: true,
  account_username: "user",
  existing_phones: [],
};

const sampleAddress = {
  full_name: "Jane Doe",
  street_number: "123",
  street_name: "Main St",
  city: "Denver",
  state: "CO",
  zip_code: "80202",
  email: "jane@example.com",
  address_type: "residential",
  country: "US",
};

describe("useWizardE911", () => {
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

  it("starts in a loading state with empty address types", () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    expect(result.current.isLoadingAddressTypes).toBe(true);
    expect(result.current.addressTypes).toEqual([]);
  });

  it("loads address types on mount", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockAddressTypes),
      }),
    );

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() => expect(result.current.addressTypes.length).toBe(2));
    expect(result.current.addressTypes[0].code).toBe("residential");
    expect(result.current.isLoadingAddressTypes).toBe(false);
  });

  it("falls back to empty address types when the query errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ detail: "boom" }),
      }),
    );

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() =>
      expect(result.current.isLoadingAddressTypes).toBe(false),
    );
    expect(result.current.addressTypes).toEqual([]);
  });

  it("configures e911 and invalidates the wizard status", async () => {
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    const fetchMock = vi.fn().mockImplementation((url: string) => {
      const data = url.includes("configure-e911")
        ? mockConfigResult
        : mockAddressTypes;
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(data),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() =>
      expect(result.current.isLoadingAddressTypes).toBe(false),
    );

    await act(async () => {
      await result.current.configureE911(sampleAddress);
    });

    await waitFor(() =>
      expect(result.current.configResult?.configured).toBe(true),
    );
    expect(result.current.configResult?.did).toBe("3035551234");

    const configCall = fetchMock.mock.calls.find((call) =>
      String(call[0]).includes("configure-e911"),
    );
    expect(configCall?.[1]?.method).toBe("POST");
    expect(JSON.parse(configCall?.[1]?.body as string)).toEqual(sampleAddress);
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: WIZARD_STATUS_KEY,
    });
  });

  it("surfaces a configure error and does not invalidate status", async () => {
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("configure-e911")) {
          return Promise.resolve({
            ok: false,
            status: 422,
            json: () => Promise.resolve({ detail: "Invalid address" }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(mockAddressTypes),
        });
      }),
    );

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() =>
      expect(result.current.isLoadingAddressTypes).toBe(false),
    );

    await act(async () => {
      await expect(result.current.configureE911(sampleAddress)).rejects.toThrow(
        "Invalid address",
      );
    });

    await waitFor(() => expect(result.current.configError).toBeTruthy());
    expect(result.current.configResult).toBeUndefined();
    expect(invalidateSpy).not.toHaveBeenCalled();
  });

  it("resets the configure mutation state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const data = url.includes("configure-e911")
          ? mockConfigResult
          : mockAddressTypes;
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() =>
      expect(result.current.isLoadingAddressTypes).toBe(false),
    );

    await act(async () => {
      await result.current.configureE911(sampleAddress);
    });

    await waitFor(() => expect(result.current.configResult).toBeDefined());

    act(() => {
      result.current.resetConfig();
    });

    await waitFor(() => expect(result.current.configResult).toBeUndefined());
  });

  it("skips e911 and writes the returned status into the cache", async () => {
    const setQueryDataSpy = vi.spyOn(queryClient, "setQueryData");

    const fetchMock = vi.fn().mockImplementation((url: string) => {
      const data = url.includes("skip-e911")
        ? mockSkipStatus
        : mockAddressTypes;
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(data),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() =>
      expect(result.current.isLoadingAddressTypes).toBe(false),
    );

    await act(async () => {
      await result.current.skipE911();
    });

    const skipCall = fetchMock.mock.calls.find((call) =>
      String(call[0]).includes("skip-e911"),
    );
    expect(skipCall?.[1]?.method).toBe("POST");
    expect(JSON.parse(skipCall?.[1]?.body as string)).toEqual({
      acknowledged: true,
    });

    expect(setQueryDataSpy).toHaveBeenCalledWith(
      WIZARD_STATUS_KEY,
      mockSkipStatus,
    );
    expect(queryClient.getQueryData(WIZARD_STATUS_KEY)).toEqual(mockSkipStatus);
  });

  it("propagates a skip error without updating the cache", async () => {
    const setQueryDataSpy = vi.spyOn(queryClient, "setQueryData");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("skip-e911")) {
          return Promise.resolve({
            ok: false,
            status: 500,
            json: () => Promise.resolve({ detail: "Cannot skip" }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(mockAddressTypes),
        });
      }),
    );

    const { result } = renderHook(() => useWizardE911(), { wrapper });

    await waitFor(() =>
      expect(result.current.isLoadingAddressTypes).toBe(false),
    );

    await act(async () => {
      await expect(result.current.skipE911()).rejects.toThrow("Cannot skip");
    });

    expect(setQueryDataSpy).not.toHaveBeenCalled();
    expect(queryClient.getQueryData(WIZARD_STATUS_KEY)).toBeUndefined();
  });
});
