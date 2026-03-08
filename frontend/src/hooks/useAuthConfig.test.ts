import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useAuthConfig } from "./useAuthConfig";

vi.mock("../api/auth", () => ({
  fetchAuthConfig: vi.fn().mockResolvedValue({
    password_auth_enabled: true,
    oauth_providers: ["google"],
  }),
}));

describe("useAuthConfig", () => {
  it("returns auth config after loading", async () => {
    const { result } = renderHook(() => useAuthConfig());
    expect(result.current.isLoading).toBe(true);

    await waitFor(() => {
      expect(result.current.isLoading).toBe(false);
    });

    expect(result.current.data).toEqual({
      password_auth_enabled: true,
      oauth_providers: ["google"],
    });
  });
});
