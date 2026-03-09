import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

// --- Types ---

export interface Member {
  id: string;
  email: string;
  name: string;
  avatar_url: string;
  joined_at: string;
}

export interface InvitedBy {
  id: string;
  name: string;
}

export interface Invitation {
  id: string;
  email: string;
  status: "pending" | "fulfilled" | "cancelled";
  invited_by: InvitedBy;
  created_at: string;
}

export interface InviteResponse {
  id: string;
  email: string;
  status: string;
  created_at: string;
}

// --- Query keys ---

const membersKey = ["account", "members"] as const;
const invitationsKey = ["account", "invitations"] as const;

// --- Hooks ---

export function useMembers() {
  return useQuery({
    queryKey: membersKey,
    queryFn: () => apiFetch<Member[]>("/api/account/members"),
  });
}

export function useInvitations() {
  return useQuery({
    queryKey: invitationsKey,
    queryFn: () => apiFetch<Invitation[]>("/api/account/invitations"),
  });
}

export function useInviteMember() {
  const queryClient = useQueryClient();
  const mutation = useMutation<InviteResponse, Error, string>({
    mutationFn: (email) =>
      apiFetch<InviteResponse>("/api/account/invitations", {
        method: "POST",
        body: JSON.stringify({ email }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: invitationsKey });
      queryClient.invalidateQueries({ queryKey: membersKey });
    },
  });

  return {
    invite: mutation.mutate,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
    reset: mutation.reset,
  };
}

export function useCancelInvitation() {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (invitationId) => {
      await apiFetch<void>(`/api/account/invitations/${invitationId}`, {
        method: "DELETE",
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: invitationsKey });
    },
  });

  return {
    cancel: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}

export function useRemoveMember() {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (userId) => {
      await apiFetch<void>(`/api/account/members/${userId}`, {
        method: "DELETE",
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: membersKey });
    },
  });

  return {
    remove: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}
