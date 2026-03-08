import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { describe, expect, it, vi } from "vitest";
import { useAuthConfig } from "./useAuthConfig";

vi.mock("../api/auth", () => ({
  fetchAuthConfig: vi.fn().mockResolvedValue({
    password_auth_enabled: true,
    oauth_providers: ["google"],
  }),
}));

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

describe("useAuthConfig", () => {
  it("returns auth config after loading", async () => {
    const { result } = renderHook(() => useAuthConfig(), {
      wrapper: createWrapper(),
    });
    expect(result.current.isLoading).toBe(true);

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(result.current.data).toEqual({
      password_auth_enabled: true,
      oauth_providers: ["google"],
    });
  });

  it("returns error state on failure", async () => {
    const { fetchAuthConfig } = await import("../api/auth");
    (fetchAuthConfig as ReturnType<typeof vi.fn>).mockRejectedValueOnce(
      new Error("Network error"),
    );

    const { result } = renderHook(() => useAuthConfig(), {
      wrapper: createWrapper(),
    });

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(result.current.isError).toBe(true);
  });
});
