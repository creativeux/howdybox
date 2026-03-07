import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, act, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSetSchedules } from "./usePhoneSchedule";

const mockSchedules = [
  {
    schedule_type: "weekday" as const,
    active_start: "08:00",
    active_end: "20:00",
  },
];

describe("useSetSchedules", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockSchedules),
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

  it("sends schedule data via PUT", async () => {
    const { result } = renderHook(() => useSetSchedules("5551234567"), {
      wrapper,
    });

    act(() => {
      result.current.setSchedules(mockSchedules);
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(mockSchedules);

    const fetchCall = vi.mocked(fetch).mock.calls[0];
    expect(fetchCall[0]).toContain("/api/v1/phones/5551234567/schedule");
    expect(fetchCall[1]?.method).toBe("PUT");
  });
});
