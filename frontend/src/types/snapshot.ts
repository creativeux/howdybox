export type SnapshotStatus = "collecting" | "complete" | "failed";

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
  actionable?: boolean;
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

export const PHASE_LABELS: Record<SnapshotPhase, string> = {
  did_config: "DID Configuration",
  call_records: "Call Records",
  account_health: "Account Health",
  routing_config: "Routing Configuration",
};
