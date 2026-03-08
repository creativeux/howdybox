import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { SnapshotReport, SnapshotSummary } from "../types/snapshot";

export function useSnapshots(did?: string) {
  return useQuery({
    queryKey: ["snapshots", did],
    queryFn: () =>
      apiFetch<SnapshotSummary[]>(
        `/api/diagnostics/snapshots?did=${encodeURIComponent(did!)}`,
      ),
    enabled: !!did,
  });
}

export function useSnapshotReport(id: string | null) {
  return useQuery({
    queryKey: ["snapshot", id],
    queryFn: () => apiFetch<SnapshotReport>(`/api/diagnostics/snapshots/${id}`),
    enabled: !!id,
  });
}
