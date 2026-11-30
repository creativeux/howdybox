import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { SetupRequired } from "../components/SetupRequired";
import { useAuth } from "../hooks/useAuth";
import {
  useFixRegistrationInterval,
  useRegistrationIntervalStatus,
} from "../hooks/useRemediation";
import { useSelectedPhone } from "../hooks/useSelectedPhone";
import { useEditionContext } from "../hooks/useEditionContext";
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
    border: "border-l-[#b83d2e]",
    bg: "bg-[#fdf5f0]",
    text: "text-[#b83d2e]",
    badge: "bg-[#b83d2e]/10 text-[#b83d2e]",
    dot: "bg-[#b83d2e]",
  },
  warning: {
    border: "border-l-[#c27d0e]",
    bg: "bg-[#fdf8ee]",
    text: "text-[#996310]",
    badge: "bg-[#c27d0e]/10 text-[#c27d0e]",
    dot: "bg-[#c27d0e]",
  },
  info: {
    border: "border-l-sky-400",
    bg: "bg-[#f0f5fd]",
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
      <div className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
        <div className="h-1 bg-[#c27d0e]" />
        <div className="p-8">
          {/* Scanning header */}
          <div className="mb-6 flex items-center gap-3">
            <span className="relative flex h-3 w-3">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#c27d0e] opacity-75" />
              <span className="relative inline-flex h-3 w-3 rounded-full bg-[#c27d0e]" />
            </span>
            <p className="text-sm font-medium text-[#2c2316]">
              Scanning configuration...
            </p>
          </div>

          {/* Progress bar */}
          <div className="mb-6 h-1.5 overflow-hidden rounded-full bg-[#f0ece4]">
            <div
              className="h-full rounded-full bg-[#c27d0e] transition-all duration-700 ease-out"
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
                        ? "bg-[#2d7a4f] text-white"
                        : isActive
                          ? "bg-[#c27d0e] text-white"
                          : "bg-[#f0ece4] text-[#b0a494]"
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
                        ? "font-medium text-[#8c7e6e]"
                        : isActive
                          ? "font-semibold text-[#2c2316]"
                          : "text-[#b0a494]"
                    }`}
                  >
                    {label}
                  </span>
                  {isActive && (
                    <span className="ml-auto font-mono text-[0.65rem] text-[#c27d0e]">
                      scanning
                    </span>
                  )}
                  {isDone && (
                    <span className="ml-auto font-mono text-[0.65rem] text-[#2d7a4f]">
                      done
                    </span>
                  )}
                </div>
              );
            })}
          </div>

          {/* Current message */}
          <p className="mt-6 text-center font-mono text-xs text-[#b0a494]">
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
      className={`rounded-lg border-[1.5px] border-l-4 border-[#e0d8ca] ${s.border} ${s.bg} px-5 py-4`}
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
        <span className="text-[0.65rem] font-medium uppercase tracking-wider text-[#b0a494]">
          {flag.section}
        </span>
      </div>
      <h3 className={`text-sm font-semibold ${s.text}`}>{flag.title}</h3>
      <p className="mt-1 text-sm leading-relaxed text-[#8c7e6e]">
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
        <span className="inline-flex items-center gap-1 rounded-full bg-[#2d7a4f]/10 px-3 py-1 text-xs font-semibold text-[#2d7a4f]">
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
        <span className="text-xs text-[#8c7e6e]">
          Current value is {status.data.current_value}s
        </span>
      </div>
    );
  }

  if (isSuccess && data) {
    return (
      <div className="flex items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-[#2d7a4f]/10 px-3 py-1 text-xs font-semibold text-[#2d7a4f]">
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
        <span className="text-xs text-[#8c7e6e]">{data.detail}</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium text-[#b83d2e]">
          {error.message}
        </span>
        <button
          type="button"
          onClick={() => {
            reset();
            fix();
          }}
          className="text-xs font-semibold text-[#b83d2e] underline hover:text-[#932f22]"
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
        className="inline-flex items-center gap-1.5 rounded-lg bg-[#c27d0e]/10 px-3 py-1.5 text-xs font-semibold text-[#c27d0e] transition-colors hover:bg-[#c27d0e]/20 disabled:opacity-50"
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
        <p className="mt-1.5 text-[0.7rem] text-[#c27d0e]">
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
    <div className="overflow-hidden rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9]">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between px-5 py-3 text-left transition-colors hover:bg-[#f0ece4]"
      >
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium text-[#2c2316]">{title}</span>
          {isEmpty && (
            <span className="rounded-full bg-[#f0ece4] px-2 py-0.5 text-[0.6rem] font-medium text-[#b0a494]">
              empty
            </span>
          )}
        </div>
        <svg
          className={`h-4 w-4 text-[#b0a494] transition-transform ${open ? "rotate-180" : ""}`}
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
        <div className="border-t border-[#e0d8ca] bg-[#faf7f2] px-5 py-4">
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-[#8c7e6e]">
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
          className="mb-4 inline-flex items-center gap-1 text-sm font-medium text-[#8c7e6e] transition-colors hover:text-[#2c2316]"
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

        <div className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
          <div className="h-1 bg-[#c27d0e]" />
          <div className="p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-bold tracking-tight text-[#2c2316]">
                  Diagnostic Report
                </h2>
                <p className="mt-1 text-sm text-[#8c7e6e]">
                  {formatTimestamp(report.created_at)}
                </p>
              </div>
              <span
                className={`rounded-full px-3 py-1 text-xs font-bold ${
                  report.status === "complete"
                    ? "bg-[#2d7a4f]/10 text-[#2d7a4f]"
                    : report.status === "failed"
                      ? "bg-[#b83d2e]/10 text-[#b83d2e]"
                      : "bg-[#c27d0e]/10 text-[#c27d0e]"
                }`}
              >
                {report.status.toUpperCase()}
              </span>
            </div>

            {/* Key facts */}
            <div className="mt-5 grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-[0.65rem] font-semibold uppercase tracking-wider text-[#8c7e6e]">
                  DID
                </p>
                <p className="mt-0.5 font-mono text-sm font-medium text-[#2c2316]">
                  {report.did || "—"}
                </p>
              </div>
              <div>
                <p className="text-[0.65rem] font-semibold uppercase tracking-wider text-[#8c7e6e]">
                  Sub-account
                </p>
                <p className="mt-0.5 font-mono text-sm font-medium text-[#2c2316]">
                  {report.sub_account}
                </p>
              </div>
              <div>
                <p className="text-[0.65rem] font-semibold uppercase tracking-wider text-[#8c7e6e]">
                  Anomalies
                </p>
                <p className="mt-0.5 text-sm font-medium text-[#2c2316]">
                  {report.anomalies.length === 0 ? (
                    <span className="text-[#2d7a4f]">None found</span>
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
          <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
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
        <div className="rounded-2xl border-[1.5px] border-[#2d7a4f]/20 bg-[#2d7a4f]/10 px-6 py-8 text-center">
          <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-[#2d7a4f]/20">
            <svg
              className="h-5 w-5 text-[#2d7a4f]"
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
          <p className="text-sm font-semibold text-[#2d7a4f]">
            All checks passed
          </p>
          <p className="mt-1 text-xs text-[#2d7a4f]/80">
            No configuration anomalies detected.
          </p>
        </div>
      )}

      {/* Collection errors */}
      {errorEntries.length > 0 && (
        <section>
          <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Collection Errors
          </h3>
          <div className="overflow-hidden rounded-lg border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0]">
            {errorEntries.map(([key, msg]) => (
              <div
                key={key}
                className="flex gap-3 border-b border-[#e8c8b8]/60 px-5 py-3 last:border-b-0"
              >
                <span className="shrink-0 font-mono text-xs font-medium text-[#b83d2e]">
                  {key}
                </span>
                <span className="text-xs text-[#b83d2e]/80">{msg}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Raw data */}
      <section>
        <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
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
      className="flex w-full items-center gap-4 border-b border-[#e0d8ca]/60 px-5 py-3.5 text-left transition-colors last:border-b-0 hover:bg-[#f0ece4]"
    >
      {/* Status dot */}
      <span
        className={`h-2.5 w-2.5 shrink-0 rounded-full shadow-sm ${
          snapshot.status === "complete"
            ? "bg-[#2d7a4f]"
            : snapshot.status === "failed"
              ? "bg-[#b83d2e]"
              : "bg-[#c27d0e]"
        }`}
      />

      {/* Info */}
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-[#2c2316]">
          {snapshot.did || "Unknown DID"}
          <span className="ml-2 font-mono text-[0.7rem] text-[#b0a494]">
            {snapshot.sub_account}
          </span>
        </p>
        <div className="flex items-center gap-2">
          <span className="text-xs text-[#b0a494]">
            {timeAgo(snapshot.created_at)}
          </span>
          {/* Badges — inline on mobile */}
          <div className="flex items-center gap-1.5 sm:hidden">
            {snapshot.anomaly_count > 0 && (
              <span className="rounded-full bg-[#c27d0e]/10 px-2 py-0.5 text-[0.6rem] font-bold text-[#c27d0e]">
                {snapshot.anomaly_count} flag
                {snapshot.anomaly_count !== 1 && "s"}
              </span>
            )}
            {snapshot.collection_error_count > 0 && (
              <span className="rounded-full bg-[#b83d2e]/10 px-2 py-0.5 text-[0.6rem] font-bold text-[#b83d2e]">
                {snapshot.collection_error_count} error
                {snapshot.collection_error_count !== 1 && "s"}
              </span>
            )}
            {snapshot.anomaly_count === 0 &&
              snapshot.collection_error_count === 0 && (
                <span className="rounded-full bg-[#2d7a4f]/10 px-2 py-0.5 text-[0.6rem] font-bold text-[#2d7a4f]">
                  clean
                </span>
              )}
          </div>
        </div>
      </div>

      {/* Badges — separate column on desktop */}
      <div className="hidden shrink-0 items-center gap-2 sm:flex">
        {snapshot.anomaly_count > 0 && (
          <span className="rounded-full bg-[#c27d0e]/10 px-2 py-0.5 text-[0.6rem] font-bold text-[#c27d0e]">
            {snapshot.anomaly_count} flag{snapshot.anomaly_count !== 1 && "s"}
          </span>
        )}
        {snapshot.collection_error_count > 0 && (
          <span className="rounded-full bg-[#b83d2e]/10 px-2 py-0.5 text-[0.6rem] font-bold text-[#b83d2e]">
            {snapshot.collection_error_count} error
            {snapshot.collection_error_count !== 1 && "s"}
          </span>
        )}
        {snapshot.anomaly_count === 0 &&
          snapshot.collection_error_count === 0 && (
            <span className="rounded-full bg-[#2d7a4f]/10 px-2 py-0.5 text-[0.6rem] font-bold text-[#2d7a4f]">
              clean
            </span>
          )}
      </div>

      {/* Chevron */}
      <svg
        className="h-4 w-4 shrink-0 text-[#b0a494]"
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
  const { user } = useAuth();
  const hasCredentials = user?.has_provider_connection ?? false;
  const { selectedDid } = useSelectedPhone();
  const [searchParams, setSearchParams] = useSearchParams();
  const capture = useSnapshot();
  const snapshots = useSnapshots(selectedDid);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedReport = useSnapshotReport(selectedId);
  // The capture reads the whole provider account: only offered when the
  // household has a dedicated one (never under shared tenancy, WS4/WS6).
  const { isDedicatedTenancy: canCapture } = useEditionContext();

  // Show trigger prompt when navigated with ?trigger=true
  const showTriggerPrompt = searchParams.get("trigger") === "true";
  const dismissTrigger = useCallback(() => {
    setSearchParams({}, { replace: true });
  }, [setSearchParams]);

  // View a completed capture immediately
  const activeReport = capture.report ?? selectedReport.data ?? null;
  const showingReport = activeReport !== null && !capture.isCapturing;

  const handleBack = useCallback(() => {
    setSelectedId(null);
    capture.reset();
    snapshots.refetch();
  }, [capture, snapshots]);

  return (
    <div className="relative min-h-screen bg-[#f5f2ec] p-8 font-sans">
      {/* Dot-grid texture */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative">
        <header className="mb-8">
          <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
            Diagnostic
          </h1>
          <p className="mt-1 text-sm text-[#8c7e6e]">
            Comprehensive VoIP configuration analysis
          </p>
          <div className="mt-3 flex items-center gap-2">
            <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </header>

        {!hasCredentials && (
          <SetupRequired description="Connect your VoIP.ms account to run diagnostics." />
        )}

        {hasCredentials && (
          <>
            {/* --- Trigger prompt from dashboard link --- */}
            {canCapture &&
              showTriggerPrompt &&
              !capture.isCapturing &&
              !showingReport && (
                <div className="mb-8 overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                  <div className="h-1 bg-[#c27d0e]" />
                  <div className="p-6 text-center">
                    <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-[#c27d0e]/10">
                      <svg
                        className="h-5 w-5 text-[#c27d0e]"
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
                    </div>
                    <h3 className="text-sm font-semibold text-[#2c2316]">
                      Run a full diagnostic?
                    </h3>
                    <p className="mx-auto mt-1 max-w-sm text-xs text-[#8c7e6e]">
                      This will scan your VoIP.ms configuration across 18+ API
                      endpoints and check for anomalies. Takes about 10 seconds.
                    </p>
                    <div className="mt-4 flex items-center justify-center gap-3">
                      <button
                        type="button"
                        onClick={() => {
                          dismissTrigger();
                          capture.start(selectedDid);
                        }}
                        className="inline-flex items-center gap-2 rounded-xl bg-[#2c2316] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#3d3224] hover:shadow-md active:scale-[0.98]"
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
                        Start Diagnostic
                      </button>
                      <button
                        type="button"
                        onClick={dismissTrigger}
                        className="rounded-xl px-4 py-2.5 text-sm font-medium text-[#8c7e6e] transition-colors hover:bg-[#f0ece4] hover:text-[#2c2316]"
                      >
                        Not now
                      </button>
                    </div>
                  </div>
                </div>
              )}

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
                <div className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                  <div className="h-1 animate-pulse bg-[#c27d0e]" />
                  <div className="flex items-center justify-center gap-3 p-12">
                    <span className="relative flex h-3 w-3">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#c27d0e] opacity-75" />
                      <span className="relative inline-flex h-3 w-3 rounded-full bg-[#c27d0e]" />
                    </span>
                    <p className="text-sm font-medium text-[#8c7e6e]">
                      Connecting to diagnostic service...
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* --- Error state (capture) --- */}
            {capture.error && !capture.isCapturing && !showingReport && (
              <div className="mb-8 rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-6 py-5">
                <p className="text-sm font-semibold text-[#b83d2e]">
                  Diagnostic capture failed
                </p>
                <p className="mt-1 text-sm text-[#b83d2e]/80">
                  {capture.error}
                </p>
                {canCapture && (
                  <button
                    type="button"
                    onClick={() => capture.start(selectedDid)}
                    className="mt-3 rounded-lg bg-[#b83d2e]/10 px-4 py-1.5 text-sm font-medium text-[#b83d2e] transition-colors hover:bg-[#b83d2e]/20"
                  >
                    Try again
                  </button>
                )}
              </div>
            )}

            {/* --- Error state (loading historical snapshot) --- */}
            {selectedReport.isError &&
              !capture.isCapturing &&
              !showingReport && (
                <div className="mb-8 rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-6 py-5">
                  <p className="text-sm font-semibold text-[#b83d2e]">
                    Unable to load snapshot report
                  </p>
                  <p className="mt-1 text-sm text-[#b83d2e]/80">
                    {selectedReport.error?.message ??
                      "An unexpected error occurred"}
                  </p>
                  <button
                    type="button"
                    onClick={handleBack}
                    className="mt-3 rounded-lg bg-[#b83d2e]/10 px-4 py-1.5 text-sm font-medium text-[#b83d2e] transition-colors hover:bg-[#b83d2e]/20"
                  >
                    Back to list
                  </button>
                </div>
              )}

            {/* --- Loading state (historical snapshot) --- */}
            {selectedReport.isLoading && !capture.isCapturing && (
              <div className="mx-auto max-w-xl">
                <div className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                  <div className="h-1 animate-pulse bg-[#c27d0e]" />
                  <div className="flex items-center justify-center gap-3 p-12">
                    <span className="relative flex h-3 w-3">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#c27d0e] opacity-75" />
                      <span className="relative inline-flex h-3 w-3 rounded-full bg-[#c27d0e]" />
                    </span>
                    <p className="text-sm font-medium text-[#8c7e6e]">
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
                {canCapture && (
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
                    <button
                      type="button"
                      onClick={() => capture.start(selectedDid)}
                      className="inline-flex items-center gap-2.5 rounded-xl bg-[#2c2316] px-6 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#3d3224] hover:shadow-md active:scale-[0.98]"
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
                    <p className="text-xs text-[#b0a494]">
                      Captures 18+ API endpoints &middot; ~10 seconds
                    </p>
                  </div>
                )}

                {/* History */}
                <section>
                  <h2 className="mb-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
                    Previous Snapshots
                  </h2>

                  {snapshots.isLoading && (
                    <div className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                      {[...Array(3)].map((_, i) => (
                        <div
                          key={i}
                          className="flex items-center gap-4 border-b border-[#e0d8ca]/60 px-5 py-3.5 last:border-b-0"
                        >
                          <div className="h-2.5 w-2.5 animate-pulse rounded-full bg-[#e0d8ca]" />
                          <div className="flex-1 space-y-1.5">
                            <div className="h-3 w-40 animate-pulse rounded bg-[#ece6da]/60" />
                            <div className="h-2.5 w-20 animate-pulse rounded bg-[#ece6da]/40" />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {snapshots.data && snapshots.data.length === 0 && (
                    <div className="rounded-2xl border-[1.5px] border-dashed border-[#e0d8ca] bg-[#fdfcf9] py-10 text-center shadow-sm">
                      <p className="text-sm text-[#b0a494]">
                        No snapshots yet. Run your first diagnostic above.
                      </p>
                    </div>
                  )}

                  {snapshots.data && snapshots.data.length > 0 && (
                    <div className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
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
                    <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-5 py-4">
                      <p className="text-sm font-medium text-[#b83d2e]">
                        Unable to load snapshot history
                      </p>
                    </div>
                  )}
                </section>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
