import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { DiagnosticsResponse } from "../api/generated/models";

export function useDiagnostics() {
  return useQuery({
    queryKey: ["diagnostics"],
    queryFn: () => apiFetch<DiagnosticsResponse>("/api/diagnostics"),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  });
}
