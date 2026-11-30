import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSnapshot } from "./useSnapshot";

type Listener = (e: MessageEvent) => void;

interface MockEventSource {
  addEventListener: ReturnType<typeof vi.fn>;
  close: ReturnType<typeof vi.fn>;
  onerror: (() => void) | null;
  readyState: number;
  url: string;
}

let mockES: MockEventSource;
let listeners: Record<string, Listener>;
let constructorSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  listeners = {};
  mockES = {
    addEventListener: vi.fn((event: string, cb: Listener) => {
      listeners[event] = cb;
    }),
    close: vi.fn(),
    onerror: null,
    readyState: 0, // CONNECTING
    url: "",
  };

  constructorSpy = vi.fn() as unknown as ReturnType<typeof vi.fn>;

  class FakeEventSource {
    static CLOSED = 2;
    addEventListener = mockES.addEventListener;
    close = mockES.close;
    readyState = mockES.readyState;
    url: string;

    set onerror(fn: (() => void) | null) {
      mockES.onerror = fn;
    }
    get onerror() {
      return mockES.onerror;
    }

    constructor(url: string) {
      (constructorSpy as (url: string) => void)(url);
      this.url = url;
      mockES.url = url;
    }
  }

  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("useSnapshot", () => {
  it("start() creates EventSource with correct URL", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    expect(constructorSpy).toHaveBeenCalledWith(
      expect.stringContaining("/api/diagnostics/snapshot"),
    );
  });

  it('start("5551234567") includes ?did=5551234567', () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start("5551234567");
    });

    expect(mockES.url).toContain("?did=5551234567");
  });

  it("isCapturing is true after start", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    expect(result.current.isCapturing).toBe(true);
  });

  it("progress event updates progress state", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    const progressData = {
      phase: "did_config",
      message: "Collecting DID configuration...",
      phase_number: 1,
      total_phases: 4,
    };

    act(() => {
      listeners.progress(
        new MessageEvent("progress", { data: JSON.stringify(progressData) }),
      );
    });

    expect(result.current.progress).toEqual(progressData);
  });

  it("complete event sets report, clears isCapturing, closes ES", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    const reportData = {
      id: "snap-1",
      created_at: "2026-03-05T00:00:00Z",
      status: "complete",
      did: "5551234567",
      sub_account: "test_sub",
      snapshot_data: {},
      raw_data: {},
      anomalies: [],
      collection_errors: {},
    };

    act(() => {
      listeners.complete(
        new MessageEvent("complete", { data: JSON.stringify(reportData) }),
      );
    });

    expect(result.current.report).toEqual(reportData);
    expect(result.current.isCapturing).toBe(false);
    expect(mockES.close).toHaveBeenCalled();
  });

  it("error event with data sets error from detail", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    act(() => {
      listeners.error(
        new MessageEvent("error", {
          data: JSON.stringify({ detail: "API exploded" }),
        }),
      );
    });

    expect(result.current.error).toBe("API exploded");
    expect(result.current.isCapturing).toBe(false);
  });

  it('error event without data sets "Connection lost" message', () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    act(() => {
      listeners.error(new MessageEvent("error", { data: "" }));
    });

    expect(result.current.error).toBe(
      "Connection lost during diagnostic capture",
    );
    expect(result.current.isCapturing).toBe(false);
  });

  it("malformed progress JSON sets error and closes ES", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    act(() => {
      listeners.progress(new MessageEvent("progress", { data: "not-json{{{" }));
    });

    expect(result.current.error).toBe("Received malformed progress data");
    expect(result.current.isCapturing).toBe(false);
    expect(mockES.close).toHaveBeenCalled();
  });

  it("malformed complete JSON sets error and closes ES", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    act(() => {
      listeners.complete(new MessageEvent("complete", { data: "not-json{{{" }));
    });

    expect(result.current.error).toBe("Received malformed report data");
    expect(result.current.isCapturing).toBe(false);
    expect(mockES.close).toHaveBeenCalled();
  });

  it("reset() clears all state and closes ES", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    act(() => {
      result.current.reset();
    });

    expect(result.current.progress).toBeNull();
    expect(result.current.report).toBeNull();
    expect(result.current.error).toBeNull();
    expect(result.current.isCapturing).toBe(false);
    expect(mockES.close).toHaveBeenCalled();
  });

  it("onerror handler sets error when readyState !== CLOSED", () => {
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });

    // readyState is 0 (CONNECTING), not CLOSED (2)
    act(() => {
      mockES.onerror!();
    });

    expect(result.current.error).toBe(
      "Connection lost during diagnostic capture",
    );
    expect(result.current.isCapturing).toBe(false);
  });

  it("a refused capture (409) shows the server's message", async () => {
    const fetchSpy = vi
      .fn()
      .mockResolvedValue(
        new Response(
          JSON.stringify({ detail: "Not available on this deployment" }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        ),
      );
    vi.stubGlobal("fetch", fetchSpy);
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start("5551234567");
    });
    act(() => {
      listeners.error(new MessageEvent("error", { data: "" }));
    });

    await waitFor(() =>
      expect(result.current.error).toBe("Not available on this deployment"),
    );
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining(
        "/api/diagnostics/snapshot/availability?did=5551234567",
      ),
      expect.anything(),
    );
    expect(result.current.isCapturing).toBe(false);
  });

  it("an available capture keeps the connection-lost message", async () => {
    const fetchSpy = vi
      .fn()
      .mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchSpy);
    const { result } = renderHook(() => useSnapshot());

    act(() => {
      result.current.start();
    });
    act(() => {
      listeners.error(new MessageEvent("error", { data: "" }));
    });

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    expect(result.current.error).toBe(
      "Connection lost during diagnostic capture",
    );
  });
});
