import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizard } from "./useWizard";

const mockStatus = {
  session_id: "abc-123",
  path: "full",
  current_step: "welcome",
  phone_id: null,
  step_data: {},
  account_connected: false,
  account_username: null,
  existing_phones: [],
};

describe("useWizard", () => {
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

  it("fetches wizard status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockStatus),
      }),
    );

    const { result } = renderHook(() => useWizard(), { wrapper });

    await waitFor(() => expect(result.current.status).toBeDefined());
    expect(result.current.status?.current_step).toBe("welcome");
  });

  it("starts a wizard session", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockStatus),
      }),
    );

    const { result } = renderHook(() => useWizard(), { wrapper });

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    await act(async () => {
      await result.current.startWizard("full");
    });

    expect(result.current.status).toEqual(mockStatus);
  });

  it("restarts a wizard session", async () => {
    const restartedStatus = {
      ...mockStatus,
      session_id: "new-456",
      path: "has_hardware",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(mockStatus),
      })
      .mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(restartedStatus),
      });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizard(), { wrapper });

    await waitFor(() => expect(result.current.status).toBeDefined());

    await act(async () => {
      await result.current.restartWizard("has_hardware");
    });

    await waitFor(() =>
      expect(result.current.status?.session_id).toBe("new-456"),
    );
  });

  it("cancels a wizard session", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(mockStatus),
      })
      .mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(undefined),
      });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizard(), { wrapper });

    await waitFor(() => expect(result.current.status).toBeDefined());

    await act(async () => {
      await result.current.cancelWizard();
    });

    // Verify cancel was called with correct endpoint
    const cancelCall = (fetchMock.mock.calls as unknown[][]).find(
      (call) => typeof call[0] === "string" && call[0].includes("/cancel"),
    );
    expect(cancelCall).toBeDefined();
  });

  it("refreshes the household's data, not the wizard's, on completion", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockStatus),
      }),
    );
    queryClient.setQueryData(["account", "dids"], []);
    queryClient.setQueryData(["wizard", "registration"], { registered: true });

    const { result } = renderHook(() => useWizard(), { wrapper });
    await waitFor(() => expect(result.current.status).toBeDefined());

    await act(async () => {
      await result.current.completeWizard();
    });

    expect(queryClient.getQueryState(["account", "dids"])?.isInvalidated).toBe(
      true,
    );
    expect(
      queryClient.getQueryState(["wizard", "registration"])?.isInvalidated,
    ).toBe(false);
  });
});
