import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import type { DIDOption } from "../types/parental-controls";
import { PhoneProvider } from "./PhoneContext";

const STORAGE_KEY = "howdybox:selectedDid";

const DIDS: DIDOption[] = [
  { did: "3035550101", description: "Kitchen" },
  { did: "3035550102", description: "Den" },
];

function wrapper({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <QueryClientProvider client={queryClient}>
      <PhoneProvider>{children}</PhoneProvider>
    </QueryClientProvider>
  );
}

/** A fetch whose /account/dids response is released by the returned fn. */
function deferredDids(body: DIDOption[]) {
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () => {
      await gate;
      return {
        ok: true,
        status: 200,
        json: () => Promise.resolve(body),
      };
    }),
  );
  return release;
}

describe("PhoneProvider", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("exposes no DID until the list has loaded, then the stored one", async () => {
    localStorage.setItem(STORAGE_KEY, "3035550102");
    const release = deferredDids(DIDS);

    const { result } = renderHook(() => useSelectedPhone(), { wrapper });

    // Stored, but not yet validated against the account's lines.
    expect(result.current.isLoading).toBe(true);
    expect(result.current.selectedDid).toBeUndefined();

    await act(async () => release());
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.selectedDid).toBe("3035550102");
  });

  it("falls back to the first DID when the stored one is not listed", async () => {
    localStorage.setItem(STORAGE_KEY, "3035559999");
    const release = deferredDids(DIDS);

    const { result } = renderHook(() => useSelectedPhone(), { wrapper });
    expect(result.current.selectedDid).toBeUndefined();

    await act(async () => release());
    await waitFor(() => expect(result.current.selectedDid).toBe("3035550101"));
    expect(localStorage.getItem(STORAGE_KEY)).toBe("3035550101");
  });

  it("selects nothing when the account has no lines", async () => {
    localStorage.setItem(STORAGE_KEY, "3035550102");
    const release = deferredDids([]);

    const { result } = renderHook(() => useSelectedPhone(), { wrapper });
    await act(async () => release());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.selectedDid).toBeUndefined();
  });

  it("persists an explicit selection", async () => {
    const release = deferredDids(DIDS);
    const { result } = renderHook(() => useSelectedPhone(), { wrapper });
    await act(async () => release());
    await waitFor(() => expect(result.current.selectedDid).toBe("3035550101"));

    act(() => result.current.setSelectedDid("3035550102"));

    expect(result.current.selectedDid).toBe("3035550102");
    expect(localStorage.getItem(STORAGE_KEY)).toBe("3035550102");
  });
});
