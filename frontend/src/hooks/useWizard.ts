import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  WizardCompleteResponse,
  WizardPath,
  WizardStatus,
  WizardStep,
} from "../types/wizard";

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
      apiFetch<WizardCompleteResponse>("/api/v1/wizard/complete", {
        method: "POST",
      }),
    // The household now has a phone: anything cached before that (the phone
    // list, its health, the balance) is out of date. The wizard's own data
    // stays, since the done screen still shows it.
    onSuccess: () =>
      queryClient.invalidateQueries({
        predicate: (query) => query.queryKey[0] !== "wizard",
      }),
  });

  const cancelMutation = useMutation({
    mutationFn: () =>
      apiFetch<void>("/api/v1/wizard/cancel", {
        method: "POST",
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY });
    },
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
    cancelWizard: cancelMutation.mutateAsync,
    isCancelling: cancelMutation.isPending,
    invalidateStatus: () =>
      queryClient.invalidateQueries({ queryKey: WIZARD_STATUS_KEY }),
  };
}

export { WIZARD_STATUS_KEY };

export const WIZARD_STATUS_POLL_MS = 5_000;

/**
 * Poll wizard status while the session is on `step`, and stop once it has
 * moved on. Shares the status cache with `useWizard`, so the wizard renders
 * the next step as soon as a poll sees it (e.g. a household provisioned by
 * an external strategy).
 */
export function useWizardStepPolling(
  step: WizardStep,
  intervalMs: number = WIZARD_STATUS_POLL_MS,
) {
  const query = useQuery({
    queryKey: WIZARD_STATUS_KEY,
    queryFn: () => apiFetch<WizardStatus>("/api/v1/wizard/status"),
    refetchInterval: (q) => {
      const current = q.state.data?.current_step;
      return current === undefined || current === step ? intervalMs : false;
    },
  });
  return {
    status: query.data,
    hasAdvanced: query.data !== undefined && query.data.current_step !== step,
    error: query.error,
  };
}
