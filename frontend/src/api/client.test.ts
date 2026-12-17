import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch } from "./client";

describe("apiFetch", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: "ok" }),
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("includes credentials: include on every request", async () => {
    await apiFetch("/test");
    const [, init] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(init.credentials).toBe("include");
  });

  it("does not set Authorization header", async () => {
    await apiFetch("/test");
    const [, init] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(init.headers["Authorization"]).toBeUndefined();
  });

  it("sends X-Requested-With header for CSRF protection", async () => {
    await apiFetch("/test");
    const [, init] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(init.headers["X-Requested-With"]).toBe("XMLHttpRequest");
  });

  it("throws ApiError on non-ok response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ detail: "Internal error" }),
      }),
    );
    await expect(apiFetch("/test")).rejects.toThrow(ApiError);
  });

  it("keeps the error code the API names", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        json: () => Promise.resolve({ detail: "Taken", code: "in_use" }),
      }),
    );
    await expect(apiFetch("/test")).rejects.toMatchObject({ code: "in_use" });
  });

  it("throws ApiError on 401 without redirecting", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: "Unauthorized" }),
      }),
    );

    await expect(apiFetch("/api/balance")).rejects.toThrow(ApiError);
    const err = await apiFetch("/api/balance").catch((e: ApiError) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(401);
  });

  it("refreshes and retries once on 401, then returns the retried result", async () => {
    let dataCalls = 0;
    const fetchMock = vi.fn((url: string) => {
      if (String(url).includes("/auth/refresh")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({}),
        });
      }
      dataCalls += 1;
      if (dataCalls === 1) {
        return Promise.resolve({
          ok: false,
          status: 401,
          json: () => Promise.resolve({ detail: "Unauthorized" }),
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: "ok" }),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const result = await apiFetch<{ data: string }>("/api/balance");

    expect(result).toEqual({ data: "ok" });
    // refresh was attempted, and the original request ran twice (initial + retry).
    expect(
      fetchMock.mock.calls.some((c) => String(c[0]).includes("/auth/refresh")),
    ).toBe(true);
    expect(dataCalls).toBe(2);
  });

  it("does not retry when the refresh fails", async () => {
    let dataCalls = 0;
    const fetchMock = vi.fn((url: string) => {
      if (String(url).includes("/auth/refresh")) {
        return Promise.resolve({
          ok: false,
          status: 401,
          json: () => Promise.resolve({}),
        });
      }
      dataCalls += 1;
      return Promise.resolve({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: "Unauthorized" }),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/balance")).rejects.toThrow(ApiError);
    // Original request ran once; refresh failed so there is no retry.
    expect(dataCalls).toBe(1);
  });

  it("does not attempt refresh for auth endpoints (avoids loops)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: "Unauthorized" }),
      }),
    );

    await expect(apiFetch("/auth/me")).rejects.toThrow(ApiError);
    const fetchMock = fetch as ReturnType<typeof vi.fn>;
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(
      fetchMock.mock.calls.some((c) => String(c[0]).includes("/auth/refresh")),
    ).toBe(false);
  });

  it("returns undefined for 204 No Content", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 204,
      }),
    );

    const result = await apiFetch("/auth/logout");
    expect(result).toBeUndefined();
  });

  it("returns undefined for an empty 202 Accepted", async () => {
    // What the server sends for a reset or confirmation request.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(null, { status: 202 })),
    );

    const result = await apiFetch("/auth/password-reset/request", {
      method: "POST",
    });
    expect(result).toBeUndefined();
  });

  it("handles JSON parse failure gracefully", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: () => Promise.reject(new Error("Invalid JSON")),
      }),
    );

    await expect(apiFetch("/test")).rejects.toThrow(ApiError);
  });
});
