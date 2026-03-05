import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { SnapshotReport, SnapshotSummary } from "../types/snapshot";

export function useSnapshots() {
  return useQuery({
    queryKey: ["snapshots"],
    queryFn: () => apiFetch<SnapshotSummary[]>("/api/diagnostics/snapshots"),
  });
}

export function useSnapshotReport(id: string | null) {
  return useQuery({
    queryKey: ["snapshot", id],
    queryFn: () => apiFetch<SnapshotReport>(`/api/diagnostics/snapshots/${id}`),
    enabled: !!id,
  });
}
