import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizardATA } from "./useWizardATA";

const mockATAConfig = {
  primary_sip_server: "denver.voip.ms",
  sip_user_id: "myaccount_kitchen",
  authenticate_id: "myaccount_kitchen",
  authenticate_password: "s3cret",
  nat_traversal: "STUN",
  stun_server: "stun.voip.ms",
  use_random_sip_port: false,
  use_random_rtp_port: false,
};

describe("useWizardATA", () => {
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

  it("starts in a loading state", () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));

    const { result } = renderHook(() => useWizardATA(), { wrapper });

    expect(result.current.isLoading).toBe(true);
    expect(result.current.config).toBeUndefined();
    expect(result.current.error).toBeNull();
  });

  it("fetches the ATA config on mount", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockATAConfig),
      }),
    );

    const { result } = renderHook(() => useWizardATA(), { wrapper });

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.config).toEqual(mockATAConfig);
    expect(result.current.error).toBeNull();
  });

  it("requests the ata-config endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockATAConfig),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizardATA(), { wrapper });

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(
      fetchMock.mock.calls.some((call) =>
        String(call[0]).includes("/api/v1/wizard/ata-config"),
      ),
    ).toBe(true);
  });

  it("surfaces an error when the query fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        json: () => Promise.resolve({ detail: "No phone configured" }),
      }),
    );

    const { result } = renderHook(() => useWizardATA(), { wrapper });

    await waitFor(() => expect(result.current.error).toBeTruthy());

    expect(result.current.config).toBeUndefined();
    expect((result.current.error as Error).message).toBe("No phone configured");
  });
});
