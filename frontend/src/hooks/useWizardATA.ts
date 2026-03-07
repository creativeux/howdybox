import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { ATAConfigResponse } from "../types/wizard";

export function useWizardATA() {
  const query = useQuery({
    queryKey: ["wizard", "ataConfig"],
    queryFn: () => apiFetch<ATAConfigResponse>("/api/v1/wizard/ata-config"),
  });

  return {
    config: query.data,
    isLoading: query.isLoading,
    error: query.error,
  };
}
