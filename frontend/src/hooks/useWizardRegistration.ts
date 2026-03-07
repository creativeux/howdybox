import { useQuery } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { apiFetch } from "../api/client";
import type { RegistrationStatusResponse } from "../types/wizard";

export function useWizardRegistration() {
  const [isPolling, setIsPolling] = useState(false);

  const query = useQuery({
    queryKey: ["wizard", "registration"],
    queryFn: () =>
      apiFetch<RegistrationStatusResponse>(
        "/api/v1/wizard/registration-status",
      ),
    refetchInterval: (q) => {
      if (!isPolling || q.state.data?.registered) return false;
      return 5_000;
    },
    enabled: isPolling,
  });

  const startPolling = useCallback(() => setIsPolling(true), []);
  const stopPolling = useCallback(() => setIsPolling(false), []);

  return {
    registrationStatus: query.data,
    isPolling: isPolling && !query.data?.registered,
    isLoading: query.isLoading,
    startPolling,
    stopPolling,
    refetch: query.refetch,
  };
}
