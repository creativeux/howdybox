import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { type ReactNode, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  useCancelInvitation,
  useInviteMember,
  useInvitations,
  useMembers,
  useRemoveMember,
} from "./useAccount";
import type { Invitation, InviteResponse, Member } from "./useAccount";

const mockMembers: Member[] = [
  {
    id: "user-1",
    email: "alice@example.com",
    name: "Alice",
    avatar_url: "",
    joined_at: "2026-01-01T00:00:00Z",
  },
  {
    id: "user-2",
    email: "bob@example.com",
    name: "Bob",
    avatar_url: "https://example.com/bob.png",
    joined_at: "2026-02-01T00:00:00Z",
  },
];

const mockInvitations: Invitation[] = [
  {
    id: "inv-1",
    email: "carol@example.com",
    status: "pending",
    invited_by: { id: "user-1", name: "Alice" },
    created_at: "2026-03-01T00:00:00Z",
  },
];

const mockInviteResponse: InviteResponse = {
  id: "inv-2",
  email: "dave@example.com",
  status: "pending",
  created_at: "2026-03-02T00:00:00Z",
};

describe("useAccount", () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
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

  describe("useMembers", () => {
    it("fetches the members list", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          json: () => Promise.resolve(mockMembers),
        }),
      );

      const { result } = renderHook(() => useMembers(), { wrapper });

      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      expect(result.current.data).toEqual(mockMembers);
    });

    it("requests the members endpoint", async () => {
      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockMembers),
      });
      vi.stubGlobal("fetch", fetchMock);

      const { result } = renderHook(() => useMembers(), { wrapper });

      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/members"),
        expect.objectContaining({ credentials: "include" }),
      );
    });

    it("surfaces an error state on failure", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: false,
          status: 500,
          json: () => Promise.resolve({ detail: "boom" }),
        }),
      );

      const { result } = renderHook(() => useMembers(), { wrapper });

      await waitFor(() => expect(result.current.isError).toBe(true));
      expect(result.current.error?.message).toBe("boom");
    });
  });

  describe("useInvitations", () => {
    it("fetches the invitations list", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          json: () => Promise.resolve(mockInvitations),
        }),
      );

      const { result } = renderHook(() => useInvitations(), { wrapper });

      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      expect(result.current.data).toEqual(mockInvitations);
    });
  });

  describe("useInviteMember", () => {
    it("posts the email and returns the invite response", async () => {
      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(mockInviteResponse),
      });
      vi.stubGlobal("fetch", fetchMock);

      const { result } = renderHook(() => useInviteMember(), { wrapper });

      act(() => {
        result.current.invite("dave@example.com");
      });

      await waitFor(() => expect(result.current.isPending).toBe(false));

      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations"),
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ email: "dave@example.com" }),
        }),
      );
    });

    it("invalidates invitations and members caches on success", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          json: () => Promise.resolve(mockInviteResponse),
        }),
      );
      const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

      const { result } = renderHook(() => useInviteMember(), { wrapper });

      act(() => {
        result.current.invite("dave@example.com");
      });

      await waitFor(() => expect(result.current.isPending).toBe(false));

      expect(invalidateSpy).toHaveBeenCalledWith({
        queryKey: ["account", "invitations"],
      });
      expect(invalidateSpy).toHaveBeenCalledWith({
        queryKey: ["account", "members"],
      });
    });

    it("exposes the error when the invite fails", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: false,
          status: 400,
          json: () => Promise.resolve({ detail: "Already invited" }),
        }),
      );

      const { result } = renderHook(() => useInviteMember(), { wrapper });

      act(() => {
        result.current.invite("dave@example.com");
      });

      await waitFor(() => expect(result.current.error).not.toBeNull());
      expect(result.current.error?.message).toBe("Already invited");
    });
  });

  describe("useCancelInvitation", () => {
    it("sends a DELETE to the invitation endpoint", async () => {
      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        status: 204,
        json: () => Promise.resolve(undefined),
      });
      vi.stubGlobal("fetch", fetchMock);

      const { result } = renderHook(() => useCancelInvitation(), { wrapper });

      act(() => {
        result.current.cancel("inv-1");
      });

      await waitFor(() => expect(result.current.isPending).toBe(false));

      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/invitations/inv-1"),
        expect.objectContaining({ method: "DELETE" }),
      );
    });

    it("invalidates the invitations cache on success", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          status: 204,
          json: () => Promise.resolve(undefined),
        }),
      );
      const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

      const { result } = renderHook(() => useCancelInvitation(), { wrapper });

      act(() => {
        result.current.cancel("inv-1");
      });

      await waitFor(() => expect(result.current.isPending).toBe(false));

      expect(invalidateSpy).toHaveBeenCalledWith({
        queryKey: ["account", "invitations"],
      });
    });
  });

  describe("useRemoveMember", () => {
    it("sends a DELETE to the member endpoint", async () => {
      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        status: 204,
        json: () => Promise.resolve(undefined),
      });
      vi.stubGlobal("fetch", fetchMock);

      const { result } = renderHook(() => useRemoveMember(), { wrapper });

      act(() => {
        result.current.remove("user-2");
      });

      await waitFor(() => expect(result.current.isPending).toBe(false));

      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/account/members/user-2"),
        expect.objectContaining({ method: "DELETE" }),
      );
    });

    it("invalidates the members cache on success", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          status: 204,
          json: () => Promise.resolve(undefined),
        }),
      );
      const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

      const { result } = renderHook(() => useRemoveMember(), { wrapper });

      act(() => {
        result.current.remove("user-2");
      });

      await waitFor(() => expect(result.current.isPending).toBe(false));

      expect(invalidateSpy).toHaveBeenCalledWith({
        queryKey: ["account", "members"],
      });
    });
  });
});
