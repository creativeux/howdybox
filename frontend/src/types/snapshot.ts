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

export interface SnapshotData {
  did_config: Record<string, string> | null;
  dids: Record<string, string>[];
  sub_account_config: Record<string, string> | null;
  sub_accounts: Record<string, string>[];
  registration: Record<string, unknown> | null;
  registrations: Record<string, string>[];
  server_info: Record<string, string>[];
  cdr_inbound: Record<string, unknown>[];
  cdr_all: Record<string, unknown>[];
  balance: Record<string, unknown> | null;
  caller_id_filters: Record<string, string>[];
  time_conditions: Record<string, string>[];
  ring_groups: Record<string, string>[];
  ivrs: Record<string, string>[];
  forwardings: Record<string, string>[];
  voicemails: Record<string, string>[];
  call_huntings: Record<string, string>[];
  queues: Record<string, string>[];
  disas: Record<string, string>[];
  sip_uris: Record<string, string>[];
}

export interface SnapshotReport {
  id: string;
  created_at: string;
  status: SnapshotStatus;
  did: string;
  sub_account: string;
  snapshot_data: SnapshotData;
  raw_data: Record<string, unknown>;
  anomalies: AnomalyFlag[];
  collection_errors: Record<string, string>;
  error?: string;
}
