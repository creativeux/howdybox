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

  it("redirects on 401 for non-auth paths", async () => {
    const originalHref = window.location.href;
    // Mock window.location
    Object.defineProperty(window, "location", {
      value: { href: originalHref },
      writable: true,
    });

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: "Unauthorized" }),
      }),
    );

    const result = await apiFetch("/api/balance");
    expect(result).toBeUndefined();
    expect(window.location.href).toBe("/login");
  });

  it("does not redirect on 401 for auth paths", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: "Unauthorized" }),
      }),
    );

    await expect(apiFetch("/auth/me")).rejects.toThrow(ApiError);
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
