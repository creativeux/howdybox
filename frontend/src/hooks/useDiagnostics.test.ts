import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useDiagnostics } from "./useDiagnostics";

const mockDiagnostics = {
  sip_registrations: [
    {
      status: "registered",
      server_name: "sip1.voip.ms",
      register_ip: "192.168.1.5",
    },
  ],
  sub_account: {
    account: "100000_VoIP",
    description: "HowdyBox Phone",
    is_active: true,
    nat: "yes",
    allowed_codecs: "ulaw;g729",
    internal_dialtime: "60",
    callerid_number: "5551234567",
  },
  did_routing: {
    did: "5551234567",
    routing_target: "account:100000_VoIP",
    routes_to_sub_account: true,
    failover_busy: "sys:busy",
    failover_unreachable: "sys:busy",
    failover_noanswer: "sys:busy",
    dialtime: "60",
  },
  checked_at: "2026-03-04T12:00:00Z",
};

describe("useDiagnostics", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockDiagnostics),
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

  it("fetches diagnostics data", async () => {
    const { result } = renderHook(() => useDiagnostics(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(result.current.data).toEqual(mockDiagnostics);
  });
});
