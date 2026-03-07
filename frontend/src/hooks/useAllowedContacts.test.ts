import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAllowedContacts } from "./useAllowedContacts";

const mockContacts = {
  contacts: [
    {
      id: "abc-123",
      phone_number: "5559876543",
      display_name: "Grandma",
      created_at: "2026-03-05T00:00:00",
    },
  ],
  total: 1,
};

describe("useAllowedContacts", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockContacts),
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

  it("fetches contacts list", async () => {
    const { result } = renderHook(() => useAllowedContacts("5551234567"), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.total).toBe(1);
    expect(result.current.data?.contacts[0].display_name).toBe("Grandma");
  });

  it("does not fetch when did is empty", async () => {
    const { result } = renderHook(() => useAllowedContacts(""), {
      wrapper,
    });

    expect(result.current.isFetching).toBe(false);
  });
});
