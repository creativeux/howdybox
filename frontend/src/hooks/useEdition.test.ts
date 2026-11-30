import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../api/generated/models";
import { useEdition } from "./useEdition";

const managed: EditionResponse = {
  edition: "managed",
  provisioning_strategy: "managed_reseller",
  provider_tenancy: "shared",
  features: ["billing"],
};

function okResponse(body: unknown) {
  return { ok: true, status: 200, json: () => Promise.resolve(body) };
}

describe("useEdition", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  function wrapper({ children }: { children: ReactNode }) {
    return createElement(
      QueryClientProvider,
      { client: queryClient },
      children,
    );
  }

  it("fetches the edition from /api/v1/meta/edition", async () => {
    const fetchMock = vi.fn().mockResolvedValue(okResponse(managed));
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useEdition(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(managed);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/meta/edition"),
      expect.anything(),
    );
  });

  it("is fetched once and served from cache to later consumers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(okResponse(managed));
    vi.stubGlobal("fetch", fetchMock);

    const first = renderHook(() => useEdition(), { wrapper });
    await waitFor(() => expect(first.result.current.isSuccess).toBe(true));
    first.unmount();

    // A remount and a concurrent consumer both read the cache.
    const second = renderHook(() => useEdition(), { wrapper });
    const third = renderHook(() => useEdition(), { wrapper });

    expect(second.result.current.data).toEqual(managed);
    expect(third.result.current.data).toEqual(managed);
    expect(second.result.current.isStale).toBe(false);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("surfaces an error when the endpoint is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("down")));

    const { result } = renderHook(() => useEdition(), { wrapper });

    await waitFor(() => expect(result.current.isError).toBe(true));
  });
});
