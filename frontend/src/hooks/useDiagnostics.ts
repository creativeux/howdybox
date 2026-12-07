import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { DiagnosticsResponse } from "../api/generated/models";

export function useDiagnostics(did?: string, enabled = true) {
  const params = did ? `?did=${encodeURIComponent(did)}` : "";
  return useQuery({
    queryKey: ["diagnostics", did],
    queryFn: () => apiFetch<DiagnosticsResponse>(`/api/diagnostics${params}`),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
    enabled,
  });
}
