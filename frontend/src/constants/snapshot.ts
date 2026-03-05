import type { SnapshotPhase } from "../types/snapshot";

export const PHASE_LABELS: Record<SnapshotPhase, string> = {
  did_config: "DID Configuration",
  call_records: "Call Records",
  account_health: "Account Health",
  routing_config: "Routing Configuration",
};
