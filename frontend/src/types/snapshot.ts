// TODO(orval): Replace with generated types from pnpm run generate-api

export type SnapshotStatus = "pending" | "collecting" | "complete" | "failed";

export type SnapshotPhase =
  | "did_config"
  | "call_records"
  | "account_health"
  | "routing_config";

export type AnomalySeverity = "critical" | "warning" | "info";

export interface SnapshotProgress {
  phase: SnapshotPhase;
  message: string;
  phase_number: number;
  total_phases: number;
}

export interface AnomalyFlag {
  id: string;
  section: string;
  severity: AnomalySeverity;
  title: string;
  detail: string;
  actionable: boolean;
}

export interface SnapshotSummary {
  id: string;
  created_at: string;
  status: SnapshotStatus;
  did: string;
  sub_account: string;
  anomaly_count: number;
  collection_error_count: number;
}

export interface SnapshotReport {
  id: string;
  created_at: string;
  status: SnapshotStatus;
  did: string;
  sub_account: string;
  snapshot_data: Record<string, unknown>;
  raw_data: Record<string, unknown>;
  anomalies: AnomalyFlag[];
  collection_errors: Record<string, string>;
  error?: string;
}
