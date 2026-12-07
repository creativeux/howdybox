import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { ATAConfigResponse, DIDOption } from "../api/generated/models";

/** Give a phone a name of the household's own. Blank clears it. */
export function useRenamePhone(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<DIDOption, Error, string>({
    mutationFn: (friendlyName) =>
      apiFetch<DIDOption>(`/api/v1/phones/${did}`, {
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
  return useQuery({
    queryKey: ["phones", did, "adapter-settings"],
    queryFn: () =>
      apiFetch<ATAConfigResponse>(`/api/v1/phones/${did}/adapter-settings`),
    enabled: enabled && !!did,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
}
