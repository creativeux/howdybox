import { useMutation, useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  RegistrationIntervalStatus,
  RemediationResult,
} from "../types/remediation";

export function useRegistrationIntervalStatus() {
  return useQuery({
    queryKey: ["registrationIntervalStatus"],
    queryFn: () =>
      apiFetch<RegistrationIntervalStatus>(
        "/api/diagnostics/remediate/registration-interval/status",
      ),
  });
}

export function useFixRegistrationInterval() {
  const mutation = useMutation<RemediationResult, Error, string | void>({
    mutationFn: (account) => {
      const params = account ? `?account=${encodeURIComponent(account)}` : "";
      return apiFetch<RemediationResult>(
        `/api/diagnostics/remediate/registration-interval${params}`,
        { method: "POST" },
      );
    },
  });

  return {
    fix: mutation.mutate,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
    data: mutation.data,
    reset: mutation.reset,
  };
}
