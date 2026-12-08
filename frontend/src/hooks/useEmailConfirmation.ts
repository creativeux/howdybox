import { useMutation, useQuery } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../api/client";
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

/**
 * Use a confirmation link as soon as there is a token: a query keyed by the
 * token rather than a mutation, so it is sent once per token and its answer
 * survives a remount (React runs effects twice in development, which would
 * lose a mutation's result). The server answers "confirmed" again for a link
 * whose address is already confirmed, so a repeat is harmless.
 *
 * `linkInvalid`: the server refused the link (unknown, or expired before the
 * address was confirmed). Any other error (no connection, the server down)
 * leaves the link usable, so `retry` can try again.
 */
export function useConfirmEmail(token: string | null) {
  const query = useQuery({
    queryKey: ["emailConfirmation", token],
    queryFn: async () => {
      const body: ConfirmEmailRequest = { token: token ?? "" };
      await apiFetch<void>("/auth/email/confirm", {
        method: "POST",
        body: JSON.stringify(body),
      });
      return true;
    },
    enabled: token !== null,
    retry: false,
    staleTime: Infinity,
    gcTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  return {
    isPending: query.isFetching,
    isSuccess: query.isSuccess,
    isError: query.isError && !query.isFetching,
    linkInvalid: query.error instanceof ApiError && query.error.status === 400,
    retry: () => void query.refetch(),
  };
}
