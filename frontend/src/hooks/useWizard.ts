import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { WizardPath, WizardStatus } from "../types/wizard";

const WIZARD_STATUS_KEY = ["wizard", "status"] as const;

export function useWizard() {
  const queryClient = useQueryClient();

  const statusQuery = useQuery({
    queryKey: WIZARD_STATUS_KEY,
    queryFn: () => apiFetch<WizardStatus>("/api/v1/wizard/status"),
    retry: (count, error) => {
      if ("status" in error && (error as { status: number }).status === 404)
        return false;
      return count < 3;
    },
  });

  const startMutation = useMutation({
    mutationFn: (path: WizardPath) =>
      apiFetch<WizardStatus>("/api/v1/wizard/start", {
        method: "POST",
        body: JSON.stringify({ path }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(WIZARD_STATUS_KEY, data);
    },
  });

  const restartMutation = useMutation({
    mutationFn: (path: WizardPath) =>
      apiFetch<WizardStatus>("/api/v1/wizard/restart", {
        method: "POST",
        body: JSON.stringify({ path }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(WIZARD_STATUS_KEY, data);
    },
  });

  const markStepComplete = useMutation({
    mutationFn: (endpoint: string) =>
      apiFetch<WizardStatus>(endpoint, { method: "POST" }),
    onSuccess: (data) => {
      queryClient.setQueryData(WIZARD_STATUS_KEY, data);
    },
  });

  const completeMutation = useMutation({
    mutationFn: () =>
      apiFetch<WizardStatus>("/api/v1/wizard/complete", { method: "POST" }),
  });

  return {
    status: statusQuery.data,
    isLoading: statusQuery.isLoading,
    error: statusQuery.error,
    refetchStatus: statusQuery.refetch,
    startWizard: startMutation.mutateAsync,
    isStarting: startMutation.isPending,
    restartWizard: restartMutation.mutateAsync,
    markStepComplete: markStepComplete.mutateAsync,
    completeWizard: completeMutation.mutateAsync,
    isCompleting: completeMutation.isPending,
    invalidateStatus: () =>
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY }),
  };
}

export { WIZARD_STATUS_KEY };
