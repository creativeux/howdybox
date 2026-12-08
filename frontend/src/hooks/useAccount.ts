import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  CreateResetLinkRequest,
  MemberResponse,
  ResetLinkResponse,
} from "../api/generated/models";

// --- Types ---

/** A household member (the generated `MemberResponse`). */
export type Member = MemberResponse;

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

export interface IncomingInvitation {
  id: string;
  account_name: string;
  invited_by: InvitedBy;
  created_at: string;
  your_phone_count: number;
  your_account_name: string;
}

// --- Query keys ---

const membersKey = ["account", "members"] as const;
const invitationsKey = ["account", "invitations"] as const;
const incomingInvitationsKey = ["account", "invitations", "incoming"] as const;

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

export function useIncomingInvitations() {
  return useQuery({
    queryKey: incomingInvitationsKey,
    queryFn: () =>
      apiFetch<IncomingInvitation[]>("/api/account/invitations/incoming"),
  });
}

export function useAcceptInvitation() {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (invitationId) => {
      await apiFetch<void>(`/api/account/invitations/${invitationId}/accept`, {
        method: "POST",
      });
    },
    onSuccess: () => {
      // Account context changed — invalidate everything
      queryClient.invalidateQueries();
    },
  });

  return {
    accept: mutation.mutateAsync,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}

export function useDeclineInvitation() {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (invitationId) => {
      await apiFetch<void>(`/api/account/invitations/${invitationId}/decline`, {
        method: "POST",
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: incomingInvitationsKey });
    },
  });

  return {
    decline: mutation.mutate,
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

export interface MakeResetLinkInput {
  userId: string;
  /** The signed-in member's own current password. */
  password: string;
}

/**
 * Make a one-time password reset link for another member of the household,
 * after confirming the signed-in member's own password. The link is returned
 * once; nothing else keeps it.
 */
export function useMakeResetLink() {
  const mutation = useMutation<ResetLinkResponse, Error, MakeResetLinkInput>({
    mutationFn: ({ userId, password }) => {
      const body: CreateResetLinkRequest = { password };
      return apiFetch<ResetLinkResponse>(
        `/api/account/members/${userId}/password-reset-link`,
        { method: "POST", body: JSON.stringify(body) },
      );
    },
  });
  return {
    makeLink: mutation.mutate,
    link: mutation.data,
    variables: mutation.variables,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}
