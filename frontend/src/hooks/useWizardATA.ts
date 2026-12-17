import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { ATAConfigResponse } from "../types/wizard";

/** `enabled: false` where the deployment never sends these settings. */
export function useWizardATA({ enabled = true }: { enabled?: boolean } = {}) {
  const query = useQuery({
    queryKey: ["wizard", "ataConfig"],
    queryFn: () => apiFetch<ATAConfigResponse>("/api/v1/wizard/ata-config"),
    enabled,
  });

  return {
    config: query.data,
    isLoading: query.isLoading,
    error: query.error,
  };
}
