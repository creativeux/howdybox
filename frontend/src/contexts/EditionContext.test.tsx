import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EditionResponse } from "../api/generated/models";
import { EDITION_TIMEOUT_MS } from "../hooks/useEdition";
import { useEditionContext } from "../hooks/useEditionContext";
import {
  EDITION_RETRY_MS,
  EditionProvider,
  SELF_HOSTED_EDITION,
} from "./EditionContext";

const managed: EditionResponse = {
  edition: "managed",
  provisioning_strategy: "managed_reseller",
  provider_tenancy: "shared",
  features: ["billing"],
};

function wrapper({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <QueryClientProvider client={queryClient}>
      <EditionProvider>{children}</EditionProvider>
    </QueryClientProvider>
  );
}

function Probe() {
  const { edition, hasFeature, isDedicatedTenancy } = useEditionContext();
  return (
    <p>
      {edition.edition}/{edition.provisioning_strategy}/
      {edition.provider_tenancy}/{String(hasFeature("billing"))}/
      {String(isDedicatedTenancy)}
    </p>
  );
}

describe("EditionProvider", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("provides the served edition to consumers", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve(managed),
      }),
    );

    render(<Probe />, { wrapper });

    expect(
      await screen.findByText("managed/managed_reseller/shared/true/false"),
    ).toBeInTheDocument();
  });

  it("is loading, with dedicated-only surfaces off, until the edition arrives", () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));

    const { result } = renderHook(() => useEditionContext(), { wrapper });

    expect(result.current.isLoading).toBe(true);
    expect(result.current.isDedicatedTenancy).toBe(false);
    expect(result.current.edition).toEqual(SELF_HOSTED_EDITION);
  });

  it.each([
    [
      "network failure",
      () => vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
    ],
    [
      "server error",
      () =>
        vi.fn().mockResolvedValue({
          ok: false,
          status: 502,
          json: () => Promise.reject(new SyntaxError("not json")),
        }),
    ],
  ])(
    "falls back to the self-host defaults on %s",
    async (_label, makeFetch) => {
      vi.stubGlobal("fetch", makeFetch());

      const { result } = renderHook(() => useEditionContext(), { wrapper });

      await waitFor(() => expect(result.current.isLoading).toBe(false));
      expect(result.current.isFallback).toBe(true);
      // The documented standard: a self-hosted UI never depends on the endpoint.
      expect(result.current.isDedicatedTenancy).toBe(true);
      expect(result.current.edition).toEqual(SELF_HOSTED_EDITION);
      expect(result.current.hasFeature("billing")).toBe(false);
    },
  );

  it("stops being a fallback once a retry answers", async () => {
    const selfHosted = {
      ok: true,
      status: 200,
      json: () => Promise.resolve(SELF_HOSTED_EDITION),
    };
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValue(selfHosted);
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useEditionContext(), { wrapper });
    await waitFor(() => expect(result.current.isFallback).toBe(true));

    act(() => result.current.retry());

    await waitFor(() => expect(result.current.isFallback).toBe(false));
    expect(result.current.edition).toEqual(SELF_HOSTED_EDITION);
  });

  it("asks again by itself after a failure", async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = vi
        .fn()
        .mockRejectedValueOnce(new TypeError("Failed to fetch"))
        .mockResolvedValue({
          ok: true,
          status: 200,
          json: () => Promise.resolve(SELF_HOSTED_EDITION),
        });
      vi.stubGlobal("fetch", fetchMock);

      const { result } = renderHook(() => useEditionContext(), { wrapper });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10);
      });
      expect(result.current.isFallback).toBe(true);
      expect(fetchMock).toHaveBeenCalledTimes(1);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(EDITION_RETRY_MS + 10);
      });
      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(result.current.isFallback).toBe(false);
      expect(result.current.isDedicatedTenancy).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("treats unlisted features as off (deny-by-default)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve(managed),
      }),
    );

    const { result } = renderHook(() => useEditionContext(), { wrapper });

    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.isFallback).toBe(false);
    expect(result.current.hasFeature("billing")).toBe(true);
    expect(result.current.hasFeature("admin")).toBe(false);
  });

  it("useEditionContext throws outside an EditionProvider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => renderHook(() => useEditionContext())).toThrow(
      "useEditionContext must be used within an EditionProvider",
    );
  });

  it("fails closed when the request hangs", async () => {
    vi.useFakeTimers();
    try {
      // Never answers; rejects only when aborted (as fetch does).
      const fetchMock = vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_resolve, reject) => {
            init.signal?.addEventListener("abort", () =>
              reject(new DOMException("aborted", "AbortError")),
            );
          }),
      );
      vi.stubGlobal("fetch", fetchMock);

      const { result } = renderHook(() => useEditionContext(), { wrapper });
      expect(result.current.isLoading).toBe(true);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(EDITION_TIMEOUT_MS + 10);
      });

      expect(result.current.isLoading).toBe(false);
      expect(result.current.isFallback).toBe(true);
      expect(result.current.edition).toEqual(SELF_HOSTED_EDITION);
      expect(result.current.isDedicatedTenancy).toBe(true);
      expect(fetchMock).toHaveBeenCalledTimes(1); // no immediate retry
    } finally {
      vi.useRealTimers();
    }
  });

  it("uses a shell's own fallback when the endpoint fails", async () => {
    // A shell for households whose service is provided for them: a failed
    // request must not show them what only a self-hosted household sees.
    const provided = {
      ...SELF_HOSTED_EDITION,
      edition: "managed" as const,
      provider_tenancy: "shared" as const,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
    );
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useEditionContext(), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={queryClient}>
          <EditionProvider fallback={provided}>{children}</EditionProvider>
        </QueryClientProvider>
      ),
    });

    await waitFor(() => expect(result.current.isFallback).toBe(true));
    expect(result.current.edition).toEqual(provided);
    expect(result.current.isDedicatedTenancy).toBe(false);
  });
});
