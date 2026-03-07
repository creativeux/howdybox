import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { AccountConnectionResponse } from "../types/wizard";
import { WIZARD_STATUS_KEY } from "./useWizard";

export function useWizardAccount() {
  const queryClient = useQueryClient();

  const serverIpQuery = useQuery({
    queryKey: ["wizard", "serverIp"],
    queryFn: () => apiFetch<{ ip: string }>("/api/v1/wizard/server-ip"),
  });

  const connectMutation = useMutation({
    mutationFn: ({
      username,
      password,
    }: {
      username: string;
      password: string;
    }) =>
      apiFetch<AccountConnectionResponse>("/api/v1/wizard/connect-account", {
        method: "POST",
        body: JSON.stringify({
          api_username: username,
          api_password: password,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY });
    },
  });

  return {
    serverIp: serverIpQuery.data?.ip,
    isLoadingIp: serverIpQuery.isLoading,
    connectAccount: connectMutation.mutateAsync,
    isConnecting: connectMutation.isPending,
    connectionResult: connectMutation.data,
    connectionError: connectMutation.error,
    resetConnection: connectMutation.reset,
  };
}
