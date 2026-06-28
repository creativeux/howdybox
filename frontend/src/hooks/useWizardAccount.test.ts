import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWizardAccount } from "./useWizardAccount";
import { WIZARD_STATUS_KEY } from "./useWizard";

const mockServerIp = { ip: "203.0.113.7" };

const mockConnectionResult = {
  connected: true,
  balance: "25.43",
  low_balance_warning: false,
  server_ip: "203.0.113.7",
};

describe("useWizardAccount", () => {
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

  it("starts in a loading state for the server IP", () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    expect(result.current.isLoadingIp).toBe(true);
    expect(result.current.serverIp).toBeUndefined();
  });

  it("loads the server IP on mount", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockServerIp),
      }),
    );

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    await waitFor(() => expect(result.current.serverIp).toBe("203.0.113.7"));
    expect(result.current.isLoadingIp).toBe(false);
  });

  it("exposes undefined serverIp when the query errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ detail: "boom" }),
      }),
    );

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingIp).toBe(false));
    expect(result.current.serverIp).toBeUndefined();
  });

  it("connects an account and invalidates the wizard status", async () => {
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const data = url.includes("connect-account")
          ? mockConnectionResult
          : mockServerIp;
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingIp).toBe(false));

    await act(async () => {
      await result.current.connectAccount({
        username: "user",
        password: "pass",
      });
    });

    await waitFor(() =>
      expect(result.current.connectionResult?.connected).toBe(true),
    );
    expect(result.current.connectionResult?.balance).toBe("25.43");
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: WIZARD_STATUS_KEY,
    });
  });

  it("sends the credentials in snake_case to the connect endpoint", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      const data = url.includes("connect-account")
        ? mockConnectionResult
        : mockServerIp;
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(data),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingIp).toBe(false));

    await act(async () => {
      await result.current.connectAccount({
        username: "alice",
        password: "secret",
      });
    });

    const connectCall = fetchMock.mock.calls.find((call) =>
      String(call[0]).includes("connect-account"),
    );
    expect(connectCall).toBeDefined();
    expect(connectCall?.[1]?.method).toBe("POST");
    expect(JSON.parse(connectCall?.[1]?.body as string)).toEqual({
      api_username: "alice",
      api_password: "secret",
    });
  });

  it("surfaces a connection error and does not invalidate status", async () => {
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("connect-account")) {
          return Promise.resolve({
            ok: false,
            status: 401,
            json: () => Promise.resolve({ detail: "Invalid credentials" }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(mockServerIp),
        });
      }),
    );

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingIp).toBe(false));

    await act(async () => {
      await expect(
        result.current.connectAccount({
          username: "user",
          password: "wrong",
        }),
      ).rejects.toThrow("Invalid credentials");
    });

    await waitFor(() => expect(result.current.connectionError).toBeTruthy());
    expect(result.current.connectionResult).toBeUndefined();
    expect(invalidateSpy).not.toHaveBeenCalled();
  });

  it("resets the connection mutation state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        const data = url.includes("connect-account")
          ? mockConnectionResult
          : mockServerIp;
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );

    const { result } = renderHook(() => useWizardAccount(), { wrapper });

    await waitFor(() => expect(result.current.isLoadingIp).toBe(false));

    await act(async () => {
      await result.current.connectAccount({
        username: "user",
        password: "pass",
      });
    });

    await waitFor(() => expect(result.current.connectionResult).toBeDefined());

    act(() => {
      result.current.resetConnection();
    });

    await waitFor(() =>
      expect(result.current.connectionResult).toBeUndefined(),
    );
  });
});
