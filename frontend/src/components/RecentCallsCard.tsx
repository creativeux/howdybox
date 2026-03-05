import { Link } from "react-router-dom";
import { useCallLog, type CallRecord } from "../hooks/useCallLog";
import { formatPhoneNumber } from "../utils/phone";

function relativeTime(dateStr: string): string {
  const now = Date.now();
  const then = new Date(dateStr).getTime();
  if (Number.isNaN(then)) return dateStr;
  const diffMs = now - then;
  const diffMin = Math.floor(diffMs / 60_000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay}d ago`;
}

const dispositionConfig: Record<
  string,
  { label: string; bg: string; text: string; dot: string }
> = {
  answered: {
    label: "Answered",
    bg: "bg-emerald-50",
    text: "text-emerald-700",
    dot: "bg-emerald-500",
  },
  missed: {
    label: "Missed",
    bg: "bg-red-50",
    text: "text-red-700",
    dot: "bg-red-500",
  },
  busy: {
    label: "Busy",
    bg: "bg-amber-50",
    text: "text-amber-700",
    dot: "bg-amber-500",
  },
  failed: {
    label: "Failed",
    bg: "bg-gray-100",
    text: "text-gray-600",
    dot: "bg-gray-400",
  },
};

function parseCallerName(callerId: string): string | null {
  const match = callerId.match(/^"([^"]+)"/);
  return match ? match[1] : null;
}

function callerDisplay(call: CallRecord): string | null {
  if (call.direction !== "incoming") return null;
  const name = call.contact_name || parseCallerName(call.caller_id);
  if (!name) return null;
  return name;
}

export function RecentCallsCard() {
  const { data, isLoading, isError, refetch } = useCallLog();
  const recentCalls = data?.calls.slice(0, 5) ?? [];

  return (
    <div
      className="group relative overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm transition-shadow hover:shadow-md"
      style={{ fontFamily: "'DM Sans', system-ui, sans-serif" }}
    >
      {/* Warm accent strip */}
      <div className="h-1 bg-gradient-to-r from-amber-400 via-orange-400 to-rose-400" />

      <div className="p-6">
        <div className="mb-5 flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
            Recent Calls
          </h2>
          {data && (
            <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium tabular-nums text-gray-500">
              {data.calls.length}
            </span>
          )}
        </div>

        {isLoading && (
          <div className="flex flex-col gap-3">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="flex items-center gap-3">
                <div className="h-8 w-8 animate-pulse rounded-full bg-gray-100" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3 w-24 animate-pulse rounded bg-gray-100" />
                  <div className="h-2.5 w-16 animate-pulse rounded bg-gray-50" />
                </div>
              </div>
            ))}
          </div>
        )}

        {isError && (
          <div className="rounded-lg border border-red-100 bg-red-50/60 px-4 py-3">
            <p className="text-sm font-medium text-red-700">
              Unable to load recent calls
            </p>
          </div>
        )}

        {data && recentCalls.length === 0 && (
          <div className="py-8 text-center">
            <p className="text-sm text-gray-400">No recent calls</p>
          </div>
        )}

        {recentCalls.length > 0 && (
          <div className="-mx-2 flex flex-col">
            {recentCalls.map((call, i) => {
              const dispo =
                dispositionConfig[call.disposition] ?? dispositionConfig.failed;
              const name = callerDisplay(call);

              return (
                <div
                  key={call.id}
                  className="flex items-center gap-3 rounded-lg px-2 py-2.5 transition-colors hover:bg-gray-50/80"
                  style={{
                    animationName: "fadeSlideIn",
                    animationDuration: "0.35s",
                    animationTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
                    animationFillMode: "backwards",
                    animationDelay: `${i * 60}ms`,
                  }}
                >
                  {/* Direction indicator with duration chip */}
                  <div className="relative shrink-0">
                    <div
                      className={`flex h-9 w-9 items-center justify-center rounded-full text-sm font-medium ${
                        call.direction === "incoming"
                          ? "bg-emerald-50 text-emerald-600"
                          : "bg-blue-50 text-blue-600"
                      }`}
                    >
                      {call.direction === "incoming" ? "\u2199" : "\u2197"}
                    </div>
                    <span
                      className="absolute -bottom-1 -right-1.5 rounded-full bg-gray-700 px-1 py-px text-[0.55rem] font-medium leading-tight text-white shadow-sm"
                      style={{ fontFamily: "'JetBrains Mono', monospace" }}
                    >
                      {call.duration_seconds > 0
                        ? call.duration_display
                        : "\u2014"}
                    </span>
                  </div>

                  {/* Caller info */}
                  <div className="min-w-0 flex-1">
                    {name && (
                      <p className="truncate text-sm font-medium text-gray-900">
                        {name}
                      </p>
                    )}
                    <p
                      className="text-xs tabular-nums tracking-tight text-gray-500"
                      style={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: "0.7rem",
                      }}
                    >
                      {formatPhoneNumber(call.phone_number)}
                    </p>
                  </div>

                  {/* Disposition + timestamp */}
                  <div className="shrink-0 text-right">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-1.5 py-px text-[0.65rem] font-medium ${dispo.bg} ${dispo.text}`}
                    >
                      <span
                        className={`inline-block h-1 w-1 rounded-full ${dispo.dot}`}
                      />
                      {dispo.label}
                    </span>
                    <p
                      className="mt-0.5 text-[0.65rem] text-gray-400"
                      title={call.date}
                    >
                      {relativeTime(call.date)}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="flex items-center justify-between border-t border-gray-100 bg-gray-50/40 px-6 py-3">
        <Link
          to="/calls"
          className="inline-flex items-center gap-1 text-xs font-semibold text-gray-600 transition-colors hover:text-gray-900"
        >
          View all calls
          <svg
            className="h-3 w-3 transition-transform group-hover:translate-x-0.5"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2.5}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M13.5 4.5L21 12m0 0l-7.5 7.5M21 12H3"
            />
          </svg>
        </Link>
        <button
          onClick={() => refetch()}
          className="inline-flex items-center gap-1 text-xs font-medium text-gray-400 transition-colors hover:text-gray-600"
          title="Refresh"
        >
          <svg
            className="h-3.5 w-3.5"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182M20.016 4.356v4.992"
            />
          </svg>
          Refresh
        </button>
      </div>

      <style>{`
        @keyframes fadeSlideIn {
          from {
            opacity: 0;
            transform: translateY(6px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }
      `}</style>
    </div>
  );
}
