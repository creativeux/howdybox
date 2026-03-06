import { useCallback, useState } from "react";
import {
  useFixRegistrationInterval,
  useRegistrationIntervalStatus,
} from "../hooks/useRemediation";
import { useSnapshot } from "../hooks/useSnapshot";
import { useSnapshotReport, useSnapshots } from "../hooks/useSnapshots";
import { PHASE_LABELS } from "../constants/snapshot";
import type {
  AnomalyFlag,
  AnomalySeverity,
  SnapshotReport,
  SnapshotSummary,
} from "../types/snapshot";

/* ------------------------------------------------------------------ */
/*  Severity helpers                                                   */
/* ------------------------------------------------------------------ */

const SEVERITY_ORDER: AnomalySeverity[] = ["critical", "warning", "info"];

const SEVERITY_STYLES: Record<
  AnomalySeverity,
  { border: string; bg: string; text: string; badge: string; dot: string }
> = {
  critical: {
    border: "border-l-red-500",
    bg: "bg-red-50/60",
    text: "text-red-800",
    badge: "bg-red-100 text-red-700",
    dot: "bg-red-500",
  },
  warning: {
    border: "border-l-amber-400",
    bg: "bg-amber-50/50",
    text: "text-amber-800",
    badge: "bg-amber-100 text-amber-700",
    dot: "bg-amber-400",
  },
  info: {
    border: "border-l-sky-400",
    bg: "bg-sky-50/40",
    text: "text-sky-800",
    badge: "bg-sky-100 text-sky-700",
    dot: "bg-sky-400",
  },
};

function severityLabel(s: AnomalySeverity): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/* ------------------------------------------------------------------ */
/*  Utility                                                            */
/* ------------------------------------------------------------------ */

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function timeAgo(iso: string): string {
  const normalized =
    iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : iso + "Z";
  const diff = Date.now() - new Date(normalized).getTime();
  const seconds = Math.max(0, Math.floor(diff / 1000));
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

/* ------------------------------------------------------------------ */
/*  Progress Indicator                                                 */
/* ------------------------------------------------------------------ */

function CaptureProgress({
  phaseNumber,
  totalPhases,
  message,
}: {
  phaseNumber: number;
  totalPhases: number;
  message: string;
}) {
  const phases = Object.values(PHASE_LABELS);
  const pct = (phaseNumber / totalPhases) * 100;

  return (
    <div className="mx-auto max-w-xl">
      <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
        <div className="h-1 bg-gradient-to-r from-orange-400 via-amber-500 to-yellow-500" />
        <div className="p-8">
          {/* Scanning header */}
          <div className="mb-6 flex items-center gap-3">
            <span className="relative flex h-3 w-3">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-75" />
              <span className="relative inline-flex h-3 w-3 rounded-full bg-amber-500" />
            </span>
            <p className="text-sm font-medium text-gray-900">
              Scanning configuration...
            </p>
          </div>

          {/* Progress bar */}
          <div className="mb-6 h-1.5 overflow-hidden rounded-full bg-gray-100">
            <div
              className="h-full rounded-full bg-gradient-to-r from-orange-400 to-amber-500 transition-all duration-700 ease-out"
              style={{ width: `${pct}%` }}
            />
          </div>

          {/* Phase list */}
          <div className="space-y-3">
            {phases.map((label, i) => {
              const step = i + 1;
              const isActive = step === phaseNumber;
              const isDone = step < phaseNumber;

              return (
                <div key={label} className="flex items-center gap-3">
                  {/* Step indicator */}
                  <div
                    className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[0.65rem] font-bold transition-colors ${
                      isDone
                        ? "bg-emerald-500 text-white"
                        : isActive
                          ? "bg-amber-500 text-white"
                          : "bg-gray-100 text-gray-400"
                    }`}
                  >
                    {isDone ? (
                      <svg
                        className="h-3 w-3"
                        fill="none"
                        viewBox="0 0 24 24"
                        stroke="currentColor"
                        strokeWidth={3}
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          d="M5 13l4 4L19 7"
                        />
                      </svg>
                    ) : (
                      step
                    )}
                  </div>
                  <span
                    className={`text-sm ${
                      isDone
                        ? "font-medium text-gray-500"
                        : isActive
                          ? "font-semibold text-gray-900"
                          : "text-gray-400"
                    }`}
                  >
                    {label}
                  </span>
                  {isActive && (
                    <span className="ml-auto font-mono text-[0.65rem] text-amber-600">
                      scanning
                    </span>
                  )}
                  {isDone && (
                    <span className="ml-auto font-mono text-[0.65rem] text-emerald-600">
                      done
                    </span>
                  )}
                </div>
              );
            })}
          </div>

          {/* Current message */}
          <p className="mt-6 text-center font-mono text-xs text-gray-400">
            {message}
          </p>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Anomaly Card                                                       */
/* ------------------------------------------------------------------ */

function AnomalyCard({
  flag,
  action,
}: {
  flag: AnomalyFlag;
  action?: React.ReactNode;
}) {
  const s = SEVERITY_STYLES[flag.severity];

  return (
    <div
      className={`rounded-lg border border-l-4 border-gray-200 ${s.border} ${s.bg} px-5 py-4`}
    >
      <div className="mb-1 flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${s.dot}`} />
        <span
          className={`rounded-full px-2 py-0.5 text-[0.6rem] font-bold uppercase tracking-wider ${s.badge}`}
        >
          {severityLabel(flag.severity)}
        </span>
        {flag.actionable && (
          <span className="rounded-full bg-violet-100 px-2 py-0.5 text-[0.6rem] font-bold uppercase tracking-wider text-violet-700">
            Actionable
          </span>
        )}
        <span className="text-[0.65rem] font-medium uppercase tracking-wider text-gray-400">
          {flag.section}
        </span>
      </div>
      <h3 className={`text-sm font-semibold ${s.text}`}>{flag.title}</h3>
      <p className="mt-1 text-sm leading-relaxed text-gray-600">
        {flag.detail}
      </p>
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

function FixRegistrationIntervalButton({
  snapshotValue,
}: {
  snapshotValue?: string;
}) {
  const status = useRegistrationIntervalStatus();
  const { fix, isPending, isSuccess, error, data, reset } =
    useFixRegistrationInterval();

  // Pre-check: if live value is already correct, show resolved state
  if (status.data && !status.data.needs_fix && !isSuccess) {
    return (
      <div className="flex items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
          <svg
            className="h-3 w-3"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={3}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M5 13l4 4L19 7"
            />
          </svg>
          Already Resolved
        </span>
        <span className="text-xs text-gray-500">
          Current value is {status.data.current_value}s
        </span>
      </div>
    );
  }

  if (isSuccess && data) {
    return (
      <div className="flex items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
          <svg
            className="h-3 w-3"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={3}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M5 13l4 4L19 7"
            />
          </svg>
          Fixed
        </span>
        <span className="text-xs text-gray-500">{data.detail}</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium text-red-600">
          {error.message}
        </span>
        <button
          type="button"
          onClick={() => {
            reset();
            fix();
          }}
          className="text-xs font-semibold text-red-700 underline hover:text-red-800"
        >
          Retry
        </button>
      </div>
    );
  }

  const hasDrifted =
    snapshotValue &&
    status.data?.current_value &&
    status.data.current_value !== snapshotValue;

  return (
    <div>
      <button
        type="button"
        onClick={() => fix()}
        disabled={isPending || status.isLoading}
        className="inline-flex items-center gap-1.5 rounded-lg bg-amber-100 px-3 py-1.5 text-xs font-semibold text-amber-800 transition-colors hover:bg-amber-200 disabled:opacity-50"
      >
        {isPending ? (
          <>
            <svg
              className="h-3 w-3 animate-spin"
              fill="none"
              viewBox="0 0 24 24"
            >
              <circle
                className="opacity-25"
                cx="12"
                cy="12"
                r="10"
                stroke="currentColor"
                strokeWidth="4"
              />
              <path
                className="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
              />
            </svg>
            Fixing...
          </>
        ) : status.isLoading ? (
          <>
            <svg
              className="h-3 w-3 animate-spin"
              fill="none"
              viewBox="0 0 24 24"
            >
              <circle
                className="opacity-25"
                cx="12"
                cy="12"
                r="10"
                stroke="currentColor"
                strokeWidth="4"
              />
              <path
                className="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
              />
            </svg>
            Checking...
          </>
        ) : (
          <>
            <svg
              className="h-3 w-3"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M21.75 6.75a4.5 4.5 0 01-4.884 4.484c-1.076-.091-2.264.071-2.95.904l-7.152 8.684a2.548 2.548 0 11-3.586-3.586l8.684-7.152c.833-.686.995-1.874.904-2.95a4.5 4.5 0 016.336-4.486l-3.276 3.276a3.004 3.004 0 002.25 2.25l3.276-3.276c.256.565.398 1.192.398 1.852z"
              />
            </svg>
            Fix Registration Interval
          </>
        )}
      </button>
      {hasDrifted && (
        <p className="mt-1.5 text-[0.7rem] text-amber-600">
          Value changed from {snapshotValue}s to {status.data!.current_value}s
          since this snapshot
        </p>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Collapsible raw data panel                                         */
/* ------------------------------------------------------------------ */

function DataPanel({ title, data }: { title: string; data: unknown }) {
  const [open, setOpen] = useState(false);

  if (data === undefined || data === null) return null;

  const isEmpty =
    (Array.isArray(data) && data.length === 0) ||
    (typeof data === "object" && Object.keys(data as object).length === 0);

  return (
    <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between px-5 py-3 text-left transition-colors hover:bg-gray-50/80"
      >
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium text-gray-900">{title}</span>
          {isEmpty && (
            <span className="rounded-full bg-gray-100 px-2 py-0.5 text-[0.6rem] font-medium text-gray-400">
              empty
            </span>
          )}
        </div>
        <svg
          className={`h-4 w-4 text-gray-400 transition-transform ${open ? "rotate-180" : ""}`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M19 9l-7 7-7-7"
          />
        </svg>
      </button>
      {open && (
        <div className="border-t border-gray-100 bg-gray-50/60 px-5 py-4">
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-gray-600">
            {JSON.stringify(data, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Report View                                                        */
/* ------------------------------------------------------------------ */

function ReportView({
  report,
  onBack,
}: {
  report: SnapshotReport;
  onBack: () => void;
}) {
  // Sort: actionable before informational within each severity group
  const anomaliesBySeverity = SEVERITY_ORDER.map((sev) => ({
    severity: sev,
    flags: report.anomalies
      .filter((a) => a.severity === sev)
      .sort((a, b) => (b.actionable ? 1 : 0) - (a.actionable ? 1 : 0)),
  })).filter((g) => g.flags.length > 0);

  const errorEntries = Object.entries(report.collection_errors);
  const raw = report.snapshot_data;

  return (
    <div className="space-y-8">
      {/* Back + header */}
      <div>
        <button
          type="button"
          onClick={onBack}
          className="mb-4 inline-flex items-center gap-1 text-sm font-medium text-gray-400 transition-colors hover:text-gray-600"
        >
          <svg
            className="h-4 w-4"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M15 19l-7-7 7-7"
            />
          </svg>
          Back to diagnostics
        </button>

        <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
          <div className="h-1 bg-gradient-to-r from-orange-400 via-amber-500 to-yellow-500" />
          <div className="p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-bold tracking-tight text-gray-900">
                  Diagnostic Report
                </h2>
                <p className="mt-1 text-sm text-gray-400">
                  {formatTimestamp(report.created_at)}
                </p>
              </div>
              <span
                className={`rounded-full px-3 py-1 text-xs font-bold ${
                  report.status === "complete"
                    ? "bg-emerald-50 text-emerald-700"
                    : report.status === "failed"
                      ? "bg-red-50 text-red-700"
                      : "bg-amber-50 text-amber-700"
                }`}
              >
                {report.status.toUpperCase()}
              </span>
            </div>

            {/* Key facts */}
            <div className="mt-5 grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-[0.65rem] font-semibold uppercase tracking-wider text-gray-400">
                  DID
                </p>
                <p className="mt-0.5 font-mono text-sm font-medium text-gray-900">
                  {report.did || "—"}
                </p>
              </div>
              <div>
                <p className="text-[0.65rem] font-semibold uppercase tracking-wider text-gray-400">
                  Sub-account
                </p>
                <p className="mt-0.5 font-mono text-sm font-medium text-gray-900">
                  {report.sub_account}
                </p>
              </div>
              <div>
                <p className="text-[0.65rem] font-semibold uppercase tracking-wider text-gray-400">
                  Anomalies
                </p>
                <p className="mt-0.5 text-sm font-medium text-gray-900">
                  {report.anomalies.length === 0 ? (
                    <span className="text-emerald-600">None found</span>
                  ) : (
                    <span>
                      {report.anomalies.length} flag
                      {report.anomalies.length !== 1 && "s"}
                    </span>
                  )}
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Anomalies */}
      {anomaliesBySeverity.length > 0 && (
        <section>
          <h3 className="mb-4 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
            Anomaly Flags
          </h3>
          <div className="space-y-3">
            {anomaliesBySeverity.flatMap((group) =>
              group.flags.map((flag) => (
                <AnomalyCard
                  key={flag.id}
                  flag={flag}
                  action={
                    flag.id === "long_registration_interval" ? (
                      <FixRegistrationIntervalButton
                        snapshotValue={
                          report.snapshot_data.sub_account_config?.max_expiry
                        }
                      />
                    ) : undefined
                  }
                />
              )),
            )}
          </div>
        </section>
      )}

      {/* All clear */}
      {report.anomalies.length === 0 && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 px-6 py-8 text-center">
          <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-emerald-100">
            <svg
              className="h-5 w-5 text-emerald-600"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M5 13l4 4L19 7"
              />
            </svg>
          </div>
          <p className="text-sm font-semibold text-emerald-800">
            All checks passed
          </p>
          <p className="mt-1 text-xs text-emerald-600">
            No configuration anomalies detected.
          </p>
        </div>
      )}

      {/* Collection errors */}
      {errorEntries.length > 0 && (
        <section>
          <h3 className="mb-4 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
            Collection Errors
          </h3>
          <div className="overflow-hidden rounded-lg border border-red-200 bg-red-50/40">
            {errorEntries.map(([key, msg]) => (
              <div
                key={key}
                className="flex gap-3 border-b border-red-100 px-5 py-3 last:border-b-0"
              >
                <span className="shrink-0 font-mono text-xs font-medium text-red-700">
                  {key}
                </span>
                <span className="text-xs text-red-600">{msg}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Raw data */}
      <section>
        <h3 className="mb-4 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
          Raw Configuration
        </h3>
        <div className="space-y-2">
          <DataPanel title="DID Configuration" data={raw.did_config} />
          <DataPanel title="All DIDs" data={raw.dids} />
          <DataPanel title="Registration" data={raw.registration} />
          <DataPanel title="Server Info" data={raw.server_info} />
          <DataPanel title="Sub-accounts" data={raw.sub_accounts} />
          <DataPanel title="Balance" data={raw.balance} />
          <DataPanel title="Inbound CDR" data={raw.cdr_inbound} />
          <DataPanel title="All CDR" data={raw.cdr_all} />
          <DataPanel title="Caller ID Filters" data={raw.caller_id_filters} />
          <DataPanel title="Time Conditions" data={raw.time_conditions} />
          <DataPanel title="Ring Groups" data={raw.ring_groups} />
          <DataPanel title="IVRs" data={raw.ivrs} />
          <DataPanel title="Forwardings" data={raw.forwardings} />
          <DataPanel title="Voicemails" data={raw.voicemails} />
          <DataPanel title="Call Huntings" data={raw.call_huntings} />
          <DataPanel title="Queues" data={raw.queues} />
          <DataPanel title="DISAs" data={raw.disas} />
          <DataPanel title="SIP URIs" data={raw.sip_uris} />
        </div>
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  History Row                                                        */
/* ------------------------------------------------------------------ */

function HistoryRow({
  snapshot,
  onSelect,
}: {
  snapshot: SnapshotSummary;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className="flex w-full items-center gap-4 border-b border-gray-100 px-5 py-3.5 text-left transition-colors last:border-b-0 hover:bg-gray-50/80"
    >
      {/* Status dot */}
      <span
        className={`h-2.5 w-2.5 shrink-0 rounded-full shadow-sm ${
          snapshot.status === "complete"
            ? "bg-emerald-500"
            : snapshot.status === "failed"
              ? "bg-red-500"
              : "bg-amber-400"
        }`}
      />

      {/* Info */}
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-gray-900">
          {snapshot.did || "Unknown DID"}
          <span className="ml-2 font-mono text-[0.7rem] text-gray-400">
            {snapshot.sub_account}
          </span>
        </p>
        <p className="text-xs text-gray-400">{timeAgo(snapshot.created_at)}</p>
      </div>

      {/* Badges */}
      <div className="flex shrink-0 items-center gap-2">
        {snapshot.anomaly_count > 0 && (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[0.6rem] font-bold text-amber-700">
            {snapshot.anomaly_count} flag{snapshot.anomaly_count !== 1 && "s"}
          </span>
        )}
        {snapshot.collection_error_count > 0 && (
          <span className="rounded-full bg-red-100 px-2 py-0.5 text-[0.6rem] font-bold text-red-700">
            {snapshot.collection_error_count} error
            {snapshot.collection_error_count !== 1 && "s"}
          </span>
        )}
        {snapshot.anomaly_count === 0 &&
          snapshot.collection_error_count === 0 && (
            <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[0.6rem] font-bold text-emerald-600">
              clean
            </span>
          )}
      </div>

      {/* Chevron */}
      <svg
        className="h-4 w-4 shrink-0 text-gray-300"
        fill="none"
        viewBox="0 0 24 24"
        stroke="currentColor"
        strokeWidth={2}
      >
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
      </svg>
    </button>
  );
}

/* ------------------------------------------------------------------ */
/*  Main Page                                                          */
/* ------------------------------------------------------------------ */

export function Diagnostic() {
  const capture = useSnapshot();
  const snapshots = useSnapshots();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedReport = useSnapshotReport(selectedId);

  // View a completed capture immediately
  const activeReport = capture.report ?? selectedReport.data ?? null;
  const showingReport = activeReport !== null && !capture.isCapturing;

  const handleBack = useCallback(() => {
    setSelectedId(null);
    capture.reset();
    snapshots.refetch();
  }, [capture, snapshots]);

  return (
    <div className="min-h-screen bg-gray-50 p-8 font-sans">
      <header className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-gray-900">
          Diagnostic
        </h1>
        <p className="mt-1 text-sm text-gray-400">
          Comprehensive VoIP configuration analysis
        </p>
      </header>

      {/* --- Capturing state --- */}
      {capture.isCapturing && capture.progress && (
        <CaptureProgress
          phaseNumber={capture.progress.phase_number}
          totalPhases={capture.progress.total_phases}
          message={capture.progress.message}
        />
      )}

      {/* Capturing but no progress yet (connecting) */}
      {capture.isCapturing && !capture.progress && (
        <div className="mx-auto max-w-xl">
          <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
            <div className="h-1 animate-pulse bg-gradient-to-r from-orange-400 via-amber-500 to-yellow-500" />
            <div className="flex items-center justify-center gap-3 p-12">
              <span className="relative flex h-3 w-3">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-75" />
                <span className="relative inline-flex h-3 w-3 rounded-full bg-amber-500" />
              </span>
              <p className="text-sm font-medium text-gray-500">
                Connecting to diagnostic service...
              </p>
            </div>
          </div>
        </div>
      )}

      {/* --- Error state (capture) --- */}
      {capture.error && !capture.isCapturing && !showingReport && (
        <div className="mb-8 rounded-xl border border-red-200 bg-red-50/60 px-6 py-5">
          <p className="text-sm font-semibold text-red-700">
            Diagnostic capture failed
          </p>
          <p className="mt-1 text-sm text-red-600">{capture.error}</p>
          <button
            type="button"
            onClick={() => capture.start()}
            className="mt-3 rounded-lg bg-red-100 px-4 py-1.5 text-sm font-medium text-red-700 transition-colors hover:bg-red-200"
          >
            Try again
          </button>
        </div>
      )}

      {/* --- Error state (loading historical snapshot) --- */}
      {selectedReport.isError && !capture.isCapturing && !showingReport && (
        <div className="mb-8 rounded-xl border border-red-200 bg-red-50/60 px-6 py-5">
          <p className="text-sm font-semibold text-red-700">
            Unable to load snapshot report
          </p>
          <p className="mt-1 text-sm text-red-600">
            {selectedReport.error?.message ?? "An unexpected error occurred"}
          </p>
          <button
            type="button"
            onClick={handleBack}
            className="mt-3 rounded-lg bg-red-100 px-4 py-1.5 text-sm font-medium text-red-700 transition-colors hover:bg-red-200"
          >
            Back to list
          </button>
        </div>
      )}

      {/* --- Loading state (historical snapshot) --- */}
      {selectedReport.isLoading && !capture.isCapturing && (
        <div className="mx-auto max-w-xl">
          <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
            <div className="h-1 animate-pulse bg-gradient-to-r from-orange-400 via-amber-500 to-yellow-500" />
            <div className="flex items-center justify-center gap-3 p-12">
              <span className="relative flex h-3 w-3">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-75" />
                <span className="relative inline-flex h-3 w-3 rounded-full bg-amber-500" />
              </span>
              <p className="text-sm font-medium text-gray-500">
                Loading snapshot report...
              </p>
            </div>
          </div>
        </div>
      )}

      {/* --- Report view --- */}
      {showingReport && activeReport && (
        <ReportView report={activeReport} onBack={handleBack} />
      )}

      {/* --- Idle state --- */}
      {!capture.isCapturing && !showingReport && (
        <div className="space-y-8">
          {/* Run button */}
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => capture.start()}
              className="inline-flex items-center gap-2.5 rounded-xl bg-gray-900 px-6 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-gray-800 hover:shadow-md active:scale-[0.98]"
            >
              <svg
                className="h-4 w-4"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z"
                />
              </svg>
              Run Full Diagnostic
            </button>
            <p className="text-xs text-gray-400">
              Captures 18+ API endpoints &middot; ~10 seconds
            </p>
          </div>

          {/* History */}
          <section>
            <h2 className="mb-4 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
              Previous Snapshots
            </h2>

            {snapshots.isLoading && (
              <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
                {[...Array(3)].map((_, i) => (
                  <div
                    key={i}
                    className="flex items-center gap-4 border-b border-gray-100 px-5 py-3.5 last:border-b-0"
                  >
                    <div className="h-2.5 w-2.5 animate-pulse rounded-full bg-gray-200" />
                    <div className="flex-1 space-y-1.5">
                      <div className="h-3 w-40 animate-pulse rounded bg-gray-100" />
                      <div className="h-2.5 w-20 animate-pulse rounded bg-gray-50" />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {snapshots.data && snapshots.data.length === 0 && (
              <div className="rounded-xl border border-gray-200 bg-white py-10 text-center shadow-sm">
                <p className="text-sm text-gray-400">
                  No snapshots yet. Run your first diagnostic above.
                </p>
              </div>
            )}

            {snapshots.data && snapshots.data.length > 0 && (
              <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
                {snapshots.data.map((s) => (
                  <HistoryRow
                    key={s.id}
                    snapshot={s}
                    onSelect={() => setSelectedId(s.id)}
                  />
                ))}
              </div>
            )}

            {snapshots.isError && (
              <div className="rounded-xl border border-red-100 bg-red-50/60 px-5 py-4">
                <p className="text-sm font-medium text-red-700">
                  Unable to load snapshot history
                </p>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
