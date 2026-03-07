import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { SnapshotReport, SnapshotSummary } from "../types/snapshot";

export function useSnapshots(did?: string) {
  const params = did ? `?did=${encodeURIComponent(did)}` : "";
  return useQuery({
    queryKey: ["snapshots", did],
    queryFn: () =>
      apiFetch<SnapshotSummary[]>(`/api/diagnostics/snapshots${params}`),
  });
}

export function useSnapshotReport(id: string | null) {
  return useQuery({
    queryKey: ["snapshot", id],
    queryFn: () => apiFetch<SnapshotReport>(`/api/diagnostics/snapshots/${id}`),
    enabled: !!id,
  });
}
