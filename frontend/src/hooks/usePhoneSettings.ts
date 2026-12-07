import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../api/client";
import type { ATAConfigResponse } from "../api/generated/models";

/** Give a phone a name of the household's own. Blank clears it. */
export function useRenamePhone(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: (friendlyName) =>
      apiFetch<void>(`/api/v1/phones/${did}`, {
        method: "PATCH",
        body: JSON.stringify({ friendly_name: friendlyName }),
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["account", "dids"] }),
  });
  return {
    rename: mutation.mutate,
    isPending: mutation.isPending,
    isError: mutation.isError,
    reset: mutation.reset,
  };
}

/**
 * The values a phone's adapter needs, including its line password. Fetched
 * only when asked for and never kept: it is a credential.
 */
export function useAdapterSettings(did: string | undefined, enabled: boolean) {
  const queryClient = useQueryClient();
  const queryKey = ["phones", did, "adapter-settings"];
  const query = useQuery({
    queryKey,
    queryFn: () =>
      apiFetch<ATAConfigResponse>(`/api/v1/phones/${did}/adapter-settings`),
    enabled: enabled && !!did,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  return {
    data: query.data,
    isLoading: query.isLoading,
    /** The phone has no stored settings (it was not set up here). */
    notStored: query.error instanceof ApiError && query.error.status === 404,
    /** The settings could not be fetched; nothing is known about them. */
    failed: query.isError,
    retry: () => void query.refetch(),
    /** Drop the password from memory. A paused query would keep it. */
    forget: () => queryClient.removeQueries({ queryKey }),
  };
}
