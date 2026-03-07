import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useParentalControls } from "./useParentalControls";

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
