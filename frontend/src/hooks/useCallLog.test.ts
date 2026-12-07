import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useCallLog } from "./useCallLog";

const mockResponse = {
  calls: [
    {
      id: "abc123",
      date: "2026-03-04T14:32:00",
      direction: "incoming" as const,
      phone_number: "5551234567",
      caller_id: "JOHN SMITH",
      contact_name: null,
      disposition: "answered" as const,
      duration_seconds: 154,
      duration_display: "2m 34s",
    },
  ],
  total: 1,
  stats: {
    total_calls: 1,
    incoming_calls: 1,
    outgoing_calls: 0,
    missed_calls: 0,
    total_talk_seconds: 154,
    total_talk_display: "2m 34s",
    top_callers: [],
  },
};

describe("useCallLog", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockResponse),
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

  it("fetches call log data", async () => {
    const { result } = renderHook(
      () => useCallLog({ dateFrom: "2026-03-01", dateTo: "2026-03-04" }),
      { wrapper },
    );

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data?.calls).toHaveLength(1);
    expect(result.current.data?.stats.total_calls).toBe(1);
  });

  it("passes params to API URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockResponse),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(
      () =>
        useCallLog({
          dateFrom: "2026-03-01",
          dateTo: "2026-03-04",
          disposition: "missed",
        }),
      { wrapper },
    );

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("date_from=2026-03-01");
    expect(url).toContain("date_to=2026-03-04");
    expect(url).toContain("disposition=missed");
  });

  it("sends the phone's timezone, so the dates are days where the phone is", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockResponse),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result, rerender } = renderHook(
      ({ timezone }) =>
        useCallLog({ dateFrom: "2026-03-01", dateTo: "2026-03-04", timezone }),
      { wrapper, initialProps: { timezone: "America/Denver" } },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const url = new URL(fetchMock.mock.calls[0][0] as string, "http://x");
    expect(url.searchParams.get("timezone")).toBe("America/Denver");
    expect(url.searchParams.get("date_from")).toBe("2026-03-01");
    expect(url.searchParams.get("date_to")).toBe("2026-03-04");

    // Another zone is another answer: it is asked for, not read from cache.
    rerender({ timezone: "Pacific/Honolulu" });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(fetchMock.mock.calls[1][0] as string).toContain(
      "timezone=Pacific%2FHonolulu",
    );
  });

  it("sends no timezone when none is given", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockResponse),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useCallLog(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).not.toContain("timezone");
  });

  it("handles error state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        json: () => Promise.resolve({ detail: "error" }),
      }),
    );

    const { result } = renderHook(() => useCallLog(), { wrapper });

    await waitFor(() => expect(result.current.isError).toBe(true));
  });
});
