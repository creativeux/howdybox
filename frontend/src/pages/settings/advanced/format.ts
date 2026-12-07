import type {
  AnomalyFlag,
  AnomalySeverity,
  SnapshotPhase,
  SnapshotSummary,
} from "../../../types/snapshot";

/** Most serious first. */
export const SEVERITY_ORDER: AnomalySeverity[] = [
  "critical",
  "warning",
  "info",
];

export const SEVERITY_LABEL: Record<AnomalySeverity, string> = {
  critical: "Critical",
  warning: "Warning",
  info: "Info",
};

export const SEVERITY_TONE: Record<
  AnomalySeverity,
  "danger" | "warning" | "info"
> = {
  critical: "danger",
  warning: "warning",
  info: "info",
};

/** The steps of a diagnostic, in the order the server runs them. */
export const PHASES: { phase: SnapshotPhase; label: string }[] = [
  { phase: "did_config", label: "Number configuration" },
  { phase: "call_records", label: "Call records" },
  { phase: "account_health", label: "Account health" },
  { phase: "routing_config", label: "Call routing" },
];

export interface SeverityGroup {
  severity: AnomalySeverity;
  flags: AnomalyFlag[];
}

/** Findings by severity, most serious first, actionable ones leading. */
export function groupFindings(flags: AnomalyFlag[]): SeverityGroup[] {
  return SEVERITY_ORDER.map((severity) => ({
    severity,
    flags: flags
      .filter((f) => f.severity === severity)
      .sort((a, b) => Number(b.actionable) - Number(a.actionable)),
  })).filter((g) => g.flags.length > 0);
}

/** The server sends UTC, sometimes without saying so. */
function parseUtc(iso: string): Date {
  const hasZone = iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`);
}

export function formatDay(iso: string): string {
  return parseUtc(iso).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function formatTime(iso: string): string {
  return parseUtc(iso).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function findingCount(n: number): string {
  return count(n, "finding", "findings");
}

/** What a previous diagnostic found, in a few words. */
export function summaryLine(snapshot: SnapshotSummary): string {
  const parts: string[] = [];
  if (snapshot.anomaly_count > 0) {
    parts.push(findingCount(snapshot.anomaly_count));
  }
  if (snapshot.collection_error_count > 0) {
    parts.push(
      `${count(snapshot.collection_error_count, "section", "sections")} could not be read`,
    );
  }
  return parts.length > 0 ? parts.join(", ") : "No problems found";
}

/** The most recent diagnostic in a list, whatever its order. */
export function latest(
  snapshots: SnapshotSummary[] | undefined,
): SnapshotSummary | undefined {
  return snapshots?.reduce<SnapshotSummary | undefined>(
    (newest, s) =>
      !newest || parseUtc(s.created_at) > parseUtc(newest.created_at)
        ? s
        : newest,
    undefined,
  );
}
