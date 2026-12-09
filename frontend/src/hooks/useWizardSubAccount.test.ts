import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizardSubAccount } from "./useWizardSubAccount";
import { WIZARD_STATUS_KEY } from "./useWizard";

const mockServers = {
  servers: [
    {
      hostname: "denver.voip.ms",
      name: "Denver",
      pop: "denver",
      country: "US",
      recommended: true,
    },
    {
      hostname: "seattle.voip.ms",
      name: "Seattle",
      pop: "seattle",
      country: "US",
      recommended: false,
    },
  ],
  default_server: "denver.voip.ms",
};

const mockSubAccountResult = {
  sub_account_name: "myaccount_kitchen",
  sip_username: "myaccount_kitchen",
  sip_password: "s3cret",
  pop_server: "denver.voip.ms",
};

describe("useWizardSubAccount", () => {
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

  it("starts in a loading state with empty defaults", () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    expect(result.current.isLoadingServers).toBe(true);
    expect(result.current.servers).toEqual([]);
    expect(result.current.defaultServer).toBe("");
  });

  it("loads servers and default server on mount", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockServers),
      }),
    );

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    await waitFor(() => expect(result.current.servers.length).toBe(2));
    expect(result.current.servers[0].hostname).toBe("denver.voip.ms");
    expect(result.current.defaultServer).toBe("denver.voip.ms");
    expect(result.current.isLoadingServers).toBe(false);
  });

  it("falls back to empty defaults when the query errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ detail: "boom" }),
      }),
    );

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingServers).toBe(false));
    expect(result.current.servers).toEqual([]);
    expect(result.current.defaultServer).toBe("");
  });

  it("creates a sub-account and invalidates the wizard status", async () => {
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const data = url.includes("create-sub-account")
          ? mockSubAccountResult
          : mockServers;
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingServers).toBe(false));

    await act(async () => {
      await result.current.createSubAccount({
        friendlyName: "Kitchen",
        popServer: "denver.voip.ms",
      });
    });

    await waitFor(() =>
      expect(result.current.subAccountResult?.sip_username).toBe(
        "myaccount_kitchen",
      ),
    );
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: WIZARD_STATUS_KEY,
    });
  });

  it("sends an empty name and a null server when neither is given", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      const data = url.includes("create-sub-account")
        ? mockSubAccountResult
        : mockServers;
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(data),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingServers).toBe(false));

    await act(async () => {
      await result.current.createSubAccount({});
    });

    const createCall = fetchMock.mock.calls.find((call) =>
      String(call[0]).includes("create-sub-account"),
    );
    expect(createCall?.[1]?.method).toBe("POST");
    expect(JSON.parse(createCall?.[1]?.body as string)).toEqual({
      friendly_name: "",
      pop_server: null,
    });
  });

  it("surfaces a create error and does not invalidate status", async () => {
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("create-sub-account")) {
          return Promise.resolve({
            ok: false,
            status: 422,
            json: () => Promise.resolve({ detail: "Username taken" }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(mockServers),
        });
      }),
    );

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingServers).toBe(false));

    await act(async () => {
      await expect(
        result.current.createSubAccount({ friendlyName: "Kitchen" }),
      ).rejects.toThrow("Username taken");
    });

    await waitFor(() => expect(result.current.createError).toBeTruthy());
    expect(result.current.subAccountResult).toBeUndefined();
    expect(invalidateSpy).not.toHaveBeenCalled();
  });

  it("resets the create mutation state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const data = url.includes("create-sub-account")
          ? mockSubAccountResult
          : mockServers;
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );

    const { result } = renderHook(() => useWizardSubAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingServers).toBe(false));

    await act(async () => {
      await result.current.createSubAccount({ friendlyName: "Kitchen" });
    });

    await waitFor(() => expect(result.current.subAccountResult).toBeDefined());

    act(() => {
      result.current.resetCreate();
    });

    await waitFor(() =>
      expect(result.current.subAccountResult).toBeUndefined(),
    );
  });
});
