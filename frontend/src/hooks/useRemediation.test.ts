import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  useFixRegistrationInterval,
  useRegistrationIntervalStatus,
} from "./useRemediation";

const mockResult = {
  action: "fix_registration_interval",
  success: true,
  previous_value: "3600",
  new_value: "120",
  detail: "Registration interval updated from 3600s to 120s",
};

describe("useFixRegistrationInterval", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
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

  it("sends POST request and returns result", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockResult),
      }),
    );

    const { result } = renderHook(() => useFixRegistrationInterval(), {
      wrapper,
    });

    act(() => {
      result.current.fix();
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data).toEqual(mockResult);

    const fetchMock = vi.mocked(fetch);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("/api/diagnostics/remediate/registration-interval");
    expect(init?.method).toBe("POST");
  });

  it("passes account parameter in URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockResult),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useFixRegistrationInterval(), {
      wrapper,
    });

    act(() => {
      result.current.fix("my_sub");
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("account=my_sub");
  });

  it("handles error state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        json: () =>
          Promise.resolve({
            detail: "Unable to update registration interval",
          }),
      }),
    );

    const { result } = renderHook(() => useFixRegistrationInterval(), {
      wrapper,
    });

    act(() => {
      result.current.fix();
    });

    await waitFor(() => expect(result.current.error).not.toBeNull());
  });
});

describe("useRegistrationIntervalStatus", () => {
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

  it("returns needs_fix true when value is too high", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve({ current_value: "3600", needs_fix: true }),
      }),
    );

    const { result } = renderHook(() => useRegistrationIntervalStatus(), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data?.needs_fix).toBe(true);
    expect(result.current.data?.current_value).toBe("3600");
  });

  it("returns needs_fix false when value is correct", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve({ current_value: "120", needs_fix: false }),
      }),
    );

    const { result } = renderHook(() => useRegistrationIntervalStatus(), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data?.needs_fix).toBe(false);
    expect(result.current.data?.current_value).toBe("120");
  });
});
