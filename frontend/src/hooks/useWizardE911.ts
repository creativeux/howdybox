import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { E911ConfigResponse, WizardStatus } from "../types/wizard";
import { WIZARD_STATUS_KEY } from "./useWizard";

interface E911Address {
  street_number: string;
  street_name: string;
  city: string;
  state: string;
  zip: string;
}

export function useWizardE911() {
  const queryClient = useQueryClient();

  const configureMutation = useMutation({
    mutationFn: (address: E911Address) =>
      apiFetch<E911ConfigResponse>("/api/v1/wizard/configure-e911", {
        method: "POST",
        body: JSON.stringify(address),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY });
    },
  });

  const skipMutation = useMutation({
    mutationFn: () =>
      apiFetch<WizardStatus>("/api/v1/wizard/skip-e911", {
        method: "POST",
        body: JSON.stringify({ acknowledged: true }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(WIZARD_STATUS_KEY, data);
    },
  });

  return {
    configureE911: configureMutation.mutateAsync,
    isConfiguring: configureMutation.isPending,
    configResult: configureMutation.data,
    configError: configureMutation.error,
    resetConfig: configureMutation.reset,
    skipE911: skipMutation.mutateAsync,
    isSkipping: skipMutation.isPending,
  };
}
