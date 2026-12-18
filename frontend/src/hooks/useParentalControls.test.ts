import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useEnableControls, useParentalControls } from "./useParentalControls";

const mockControls = {
  did: "5551234567",
  enabled: true,
  lock_international: true,
  voicemail_id: "101",
  after_hours_action: "voicemail",
  allow_all_callers: false,
  contacts: [],
  schedules: [],
};

describe("useParentalControls", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockControls),
      }),
    );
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

  it("fetches controls status", async () => {
    const { result } = renderHook(() => useParentalControls("5551234567"), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(mockControls);
  });

  it("does not fetch when did is empty", async () => {
    const { result } = renderHook(() => useParentalControls(""), {
      wrapper,
    });

    // Should remain idle since enabled is false
    expect(result.current.isFetching).toBe(false);
  });

  it("returns error on failed fetch", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        json: () =>
          Promise.resolve({
            detail: "Parental controls not configured for 5551234567",
          }),
      }),
    );

    const { result } = renderHook(() => useParentalControls("5551234567"), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error?.message).toContain("not configured");
  });
});

describe("useEnableControls", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("tells the server which timezone the browser is in", async () => {
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
      timeZone: "America/Denver",
    } as Intl.ResolvedDateTimeFormatOptions);
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockControls),
    });
    vi.stubGlobal("fetch", fetchMock);
    const queryClient = new QueryClient();
    const { result } = renderHook(() => useEnableControls("5551234567"), {
      wrapper: ({ children }: { children: ReactNode }) =>
        createElement(QueryClientProvider, { client: queryClient }, children),
    });

    act(() => result.current.enable({ voicemail_id: "101" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body).toEqual({ timezone: "America/Denver", voicemail_id: "101" });
  });

  it("refreshes the controls after a failed enable too", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        json: () => Promise.resolve({ detail: "Could not reach the provider" }),
      }),
    );
    const queryClient = new QueryClient();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    const { result } = renderHook(() => useEnableControls("5551234567"), {
      wrapper: ({ children }: { children: ReactNode }) =>
        createElement(QueryClientProvider, { client: queryClient }, children),
    });

    act(() => result.current.enable({}));
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });
});
