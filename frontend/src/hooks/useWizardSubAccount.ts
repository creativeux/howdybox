import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { ServersResponse, SubAccountResponse } from "../types/wizard";
import { WIZARD_STATUS_KEY } from "./useWizard";

export function useWizardSubAccount() {
  const queryClient = useQueryClient();

  const serversQuery = useQuery({
    queryKey: ["wizard", "servers"],
    queryFn: () => apiFetch<ServersResponse>("/api/v1/wizard/servers"),
  });

  const createMutation = useMutation({
    mutationFn: ({
      friendlyName,
      popServer,
    }: {
      friendlyName?: string;
      popServer?: string;
    }) =>
      apiFetch<SubAccountResponse>("/api/v1/wizard/create-sub-account", {
        method: "POST",
        // The phone's name is display-only; the server picks the line's
        // username.
        body: JSON.stringify({
          friendly_name: friendlyName ?? "",
          pop_server: popServer ?? null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY });
    },
  });

  return {
    servers: serversQuery.data?.servers ?? [],
    defaultServer: serversQuery.data?.default_server ?? "",
    isLoadingServers: serversQuery.isLoading,
    createSubAccount: createMutation.mutateAsync,
    isCreating: createMutation.isPending,
    subAccountResult: createMutation.data,
    createError: createMutation.error,
    resetCreate: createMutation.reset,
  };
}
