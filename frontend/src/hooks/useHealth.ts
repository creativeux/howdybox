import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

export interface HealthResponse {
  status: string;
  database: string;
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => apiFetch<HealthResponse>("/api/health"),
    refetchInterval: 30_000,
  });
}
