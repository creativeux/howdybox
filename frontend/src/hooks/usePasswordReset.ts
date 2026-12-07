import { useMutation, useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  CompletePasswordResetRequest,
  ForgotPasswordRequest,
  ResetTokenRequest,
  ResetTokenResponse,
} from "../api/generated/models";

/**
 * "Forgot password?": ask for a reset link by email. The server answers the
 * same way whether or not the address has an account.
 */
export function useForgotPassword() {
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (email) => {
      const body: ForgotPasswordRequest = { email };
      await apiFetch<void>("/auth/password-reset/request", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
  });
  return {
    requestReset: mutation.mutate,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
  };
}

/**
 * Whose password a reset link resets (the email address), or an error when
 * the link is unknown, used or expired. Nothing is fetched without a token.
 */
export function useResetLink(token: string | null) {
  return useQuery({
    queryKey: ["passwordReset", "check", token],
    queryFn: () => {
      const body: ResetTokenRequest = { token: token ?? "" };
      return apiFetch<ResetTokenResponse>("/auth/password-reset/check", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    enabled: Boolean(token),
    retry: false,
    staleTime: Infinity,
    gcTime: 0,
  });
}

/** Set the new password with a reset link; signs the person in, then goes Home. */
export function useCompletePasswordReset() {
  const mutation = useMutation<void, Error, CompletePasswordResetRequest>({
    mutationFn: async (body) => {
      await apiFetch<void>("/auth/password-reset/complete", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: () => {
      window.location.href = "/";
    },
  });
  return {
    completeReset: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}
