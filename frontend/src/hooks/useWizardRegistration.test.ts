import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizardRegistration } from "./useWizardRegistration";

describe("useWizardRegistration", () => {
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

  it("starts and stops polling", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () =>
          Promise.resolve({
            registered: false,
            server: "",
            register_ip: "",
          }),
      }),
    );

    const { result } = renderHook(() => useWizardRegistration(), { wrapper });

    expect(result.current.isPolling).toBe(false);

    act(() => {
      result.current.startPolling();
    });

    expect(result.current.isPolling).toBe(true);

    await waitFor(() =>
      expect(result.current.registrationStatus).toBeDefined(),
    );
    expect(result.current.registrationStatus?.registered).toBe(false);

    act(() => {
      result.current.stopPolling();
    });

    expect(result.current.isPolling).toBe(false);
  });

  it("auto-stops polling when registered", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () =>
          Promise.resolve({
            registered: true,
            server: "denver.voip.ms",
            register_ip: "1.2.3.4",
          }),
      }),
    );

    const { result } = renderHook(() => useWizardRegistration(), { wrapper });

    act(() => {
      result.current.startPolling();
    });

    await waitFor(() =>
      expect(result.current.registrationStatus?.registered).toBe(true),
    );

    // Should auto-stop
    await waitFor(() => expect(result.current.isPolling).toBe(false));
  });
});
