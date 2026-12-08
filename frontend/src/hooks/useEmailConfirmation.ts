import { useMutation } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { ConfirmEmailRequest } from "../api/generated/models";

/** Email the signed-in person a link to confirm their address. */
export function useSendConfirmation() {
  const mutation = useMutation<void, Error, void>({
    mutationFn: async () => {
      await apiFetch<void>("/auth/email/confirmation", { method: "POST" });
    },
  });
  return {
    sendConfirmation: () => mutation.mutate(),
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
  };
}

/** Use a confirmation link. */
export function useConfirmEmail() {
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (token) => {
      const body: ConfirmEmailRequest = { token };
      await apiFetch<void>("/auth/email/confirm", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
  });
  return {
    confirm: mutation.mutate,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    isError: mutation.isError,
    isIdle: mutation.isIdle,
  };
}
