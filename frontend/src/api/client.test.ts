import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Mock the auth module before importing client
vi.mock("./auth", () => ({
  getToken: vi.fn(() => null),
}));

import { getToken } from "./auth";
import { ApiError, apiFetch } from "./client";

const mockedGetToken = vi.mocked(getToken);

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

  it("includes Authorization header when token exists", async () => {
    mockedGetToken.mockReturnValue("my-jwt-token");
    await apiFetch("/test");
    const [, init] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(init.headers["Authorization"]).toBe("Bearer my-jwt-token");
  });

  it("omits Authorization header when no token", async () => {
    mockedGetToken.mockReturnValue(null);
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

    await expect(apiFetch("/api/balance")).rejects.toThrow(ApiError);
    expect(window.location.href).toBe("/login");
  });
});
