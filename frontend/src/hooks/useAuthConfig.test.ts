import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthConfig } from "./useAuthConfig";

const mockConfig = {
  password_auth_enabled: true,
  oauth_providers: ["google"],
  registration_open: false,
};

describe("useAuthConfig", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockConfig),
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  function createWrapper() {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    return function Wrapper({ children }: { children: ReactNode }) {
      return createElement(
        QueryClientProvider,
        { client: queryClient },
        children,
      );
    };
  }

  it("fetches auth config from /auth/config", async () => {
    const { result } = renderHook(() => useAuthConfig(), {
      wrapper: createWrapper(),
    });
    expect(result.current.isLoading).toBe(true);

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.data).toEqual(mockConfig);
    // Typed by the generated AuthConfigResponse (no hand-written mirror).
    expect(result.current.data?.registration_open).toBe(false);
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(String(url)).toContain("/auth/config");
  });

  it("returns error state on failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ detail: "Network error" }),
      }),
    );

    const { result } = renderHook(() => useAuthConfig(), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.isError).toBe(true);
    expect(result.current.error?.message).toBe("Network error");
  });
});
