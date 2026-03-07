import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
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
    refetchInterval: isPolling ? 5_000 : false,
    enabled: isPolling,
  });

  // Auto-stop polling when registered
  if (query.data?.registered && isPolling) {
    setIsPolling(false);
  }

  return {
    registrationStatus: query.data,
    isPolling,
    isLoading: query.isLoading,
    startPolling: () => setIsPolling(true),
    stopPolling: () => setIsPolling(false),
    refetch: query.refetch,
  };
}
