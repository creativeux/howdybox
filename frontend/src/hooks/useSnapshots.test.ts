import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSnapshotReport, useSnapshots } from "./useSnapshots";

const mockSummaries = [
  {
    id: "snap-1",
    created_at: "2026-03-05T00:00:00Z",
    status: "complete",
    did: "5551234567",
    sub_account: "test_sub",
    anomaly_count: 2,
    collection_error_count: 0,
  },
];

const mockReport = {
  id: "snap-1",
  created_at: "2026-03-05T00:00:00Z",
  status: "complete",
  did: "5551234567",
  sub_account: "test_sub",
  snapshot_data: {},
  raw_data: {},
  anomalies: [],
  collection_errors: {},
};

describe("useSnapshots", () => {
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

  it("does not fetch when did is undefined", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useSnapshots(undefined), { wrapper });

    expect(result.current.fetchStatus).toBe("idle");
    expect(result.current.data).toBeUndefined();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("fetches summaries for a did and encodes the query param", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockSummaries),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useSnapshots("555 123"), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data).toEqual(mockSummaries);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/diagnostics/snapshots?did=555%20123"),
      expect.anything(),
    );
  });

  it("surfaces an error when the summaries request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ detail: "boom" }),
      }),
    );

    const { result } = renderHook(() => useSnapshots("5551234567"), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as Error).message).toBe("boom");
  });
});

describe("useSnapshotReport", () => {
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

  it("does not fetch when id is null", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useSnapshotReport(null), { wrapper });

    expect(result.current.fetchStatus).toBe("idle");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("fetches a report by id", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockReport),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useSnapshotReport("snap-1"), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data).toEqual(mockReport);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/diagnostics/snapshots/snap-1"),
      expect.anything(),
    );
  });

  it("surfaces an error when the report request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        json: () => Promise.resolve({ detail: "not found" }),
      }),
    );

    const { result } = renderHook(() => useSnapshotReport("snap-1"), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as Error).message).toBe("not found");
  });
});
