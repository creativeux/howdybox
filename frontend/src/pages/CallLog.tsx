import { useState } from "react";
import { CallRow } from "../components/CallRow";
import { SetupRequired } from "../components/SetupRequired";
import { useAuth } from "../hooks/useAuth";
import { useCallLog } from "../hooks/useCallLog";
import { useSelectedPhone } from "../hooks/useSelectedPhone";

const PAGE_SIZE = 25;

function defaultDateFrom(): string {
  const d = new Date();
  d.setDate(d.getDate() - 7);
  return d.toISOString().slice(0, 10);
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

type Filter = "all" | "missed";

export function CallLog() {
  const { user } = useAuth();
  const hasCredentials = user?.has_provider_connection ?? false;
  const { selectedDid } = useSelectedPhone();
  const [dateFrom, setDateFrom] = useState(defaultDateFrom);
  const [dateTo, setDateTo] = useState(today);
  const [filter, setFilter] = useState<Filter>("all");
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  const disposition = filter === "missed" ? "missed" : undefined;
  const { data, isLoading, isError, refetch } = useCallLog({
    dateFrom,
    dateTo,
    disposition,
    did: selectedDid,
  });

  const visibleCalls = data?.calls.slice(0, visibleCount) ?? [];
  const hasMore = data ? visibleCount < data.calls.length : false;

  return (
    <div className="relative min-h-screen bg-[#f5f2ec] p-8">
      {/* Dot-grid texture */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative">
        {/* Header */}
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
              Call Log
            </h1>
            <p className="mt-1 text-sm text-[#8c7e6e]">
              View and filter call history
            </p>
            <div className="mt-3 flex items-center gap-2">
              <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
              <div className="h-px flex-1 bg-[#e0d8ca]" />
            </div>
          </div>
          {hasCredentials && (
            <div className="flex items-center gap-2">
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1.5 text-sm text-[#2c2316] shadow-sm transition-colors focus:border-[#c27d0e] focus:outline-none focus:ring-2 focus:ring-[#c27d0e]/12"
                aria-label="Start date"
              />
              <span className="text-xs font-medium text-[#b0a494]">to</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="rounded-lg border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1.5 text-sm text-[#2c2316] shadow-sm transition-colors focus:border-[#c27d0e] focus:outline-none focus:ring-2 focus:ring-[#c27d0e]/12"
                aria-label="End date"
              />
            </div>
          )}
        </div>

        {!hasCredentials && (
          <SetupRequired description="Connect your VoIP.ms account to view call history." />
        )}

        {hasCredentials && (
          <>
            {/* Stats Bar */}
            {data && (
              <div className="mb-6 grid gap-4 sm:grid-cols-3">
                <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                  <div className="h-1 bg-[#c27d0e]" />
                  <div className="flex items-center gap-3 p-4">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#c27d0e]/10">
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
                          d="M2.25 6.75c0 8.284 6.716 15 15 15h2.25a2.25 2.25 0 002.25-2.25v-1.372c0-.516-.351-.966-.852-1.091l-4.423-1.106c-.44-.11-.902.055-1.173.417l-.97 1.293c-.282.376-.769.542-1.21.38a12.035 12.035 0 01-7.143-7.143c-.162-.441.004-.928.38-1.21l1.293-.97c.363-.271.527-.734.417-1.173L6.963 3.102a1.125 1.125 0 00-1.091-.852H4.5A2.25 2.25 0 002.25 4.5v2.25z"
                        />
                      </svg>
                    </div>
                    <div>
                      <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-[#2c2316]">
                        {data.stats.total_calls}
                      </p>
                      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
                        calls
                      </p>
                    </div>
                  </div>
                </div>
                <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                  <div className="h-1 bg-[#c27d0e]" />
                  <div className="flex items-center gap-3 p-4">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#c27d0e]/10">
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
                          d="M12 6v6h4.5m4.5 0a9 9 0 11-18 0 9 9 0 0118 0z"
                        />
                      </svg>
                    </div>
                    <div>
                      <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-[#2c2316]">
                        {data.stats.total_talk_display}
                      </p>
                      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
                        talk time
                      </p>
                    </div>
                  </div>
                </div>
                <div className="legacy-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                  <div className="h-1 bg-[#b83d2e]" />
                  <div className="flex items-center gap-3 p-4">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#b83d2e]/10">
                      <svg
                        className="h-5 w-5 text-[#b83d2e]"
                        fill="none"
                        viewBox="0 0 24 24"
                        stroke="currentColor"
                        strokeWidth={2}
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          d="M15.75 3.75L18 6m0 0l2.25 2.25M18 6l2.25-2.25M18 6l-2.25 2.25m1.5 13.5c-8.284 0-15-6.716-15-15v-2.25A2.25 2.25 0 014.5 2.25h1.372c.516 0 .966.351 1.091.852l1.106 4.423c.11.44-.055.902-.417 1.173l-1.293.97a1.062 1.062 0 00-.38 1.21 12.035 12.035 0 007.143 7.143c.441.162.928-.004 1.21-.38l.97-1.293a1.125 1.125 0 011.173-.417l4.423 1.106c.5.125.852.575.852 1.091v1.372a2.25 2.25 0 01-2.25 2.25h-2.25z"
                        />
                      </svg>
                    </div>
                    <div>
                      <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-[#b83d2e]">
                        {data.stats.missed_calls}
                      </p>
                      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
                        missed
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Stats skeleton */}
            {isLoading && (
              <div className="mb-6 grid gap-4 sm:grid-cols-3">
                {[...Array(3)].map((_, i) => (
                  <div
                    key={i}
                    className="overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm"
                  >
                    <div className="h-1 animate-pulse bg-[#e0d8ca]" />
                    <div className="space-y-2 p-4">
                      <div className="h-8 w-16 animate-pulse rounded bg-[#ece6da]/60" />
                      <div className="h-3 w-12 animate-pulse rounded bg-[#ece6da]/40" />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Filter Tabs */}
            <div className="mb-4 flex gap-2">
              <button
                onClick={() => {
                  setFilter("all");
                  setVisibleCount(PAGE_SIZE);
                }}
                className={`rounded-lg px-4 py-1.5 text-sm font-medium transition-colors ${
                  filter === "all"
                    ? "bg-[#2c2316] text-white shadow-sm"
                    : "bg-[#f0ece4] text-[#8c7e6e] hover:bg-[#e0d8ca]"
                }`}
              >
                All
              </button>
              <button
                onClick={() => {
                  setFilter("missed");
                  setVisibleCount(PAGE_SIZE);
                }}
                className={`rounded-lg px-4 py-1.5 text-sm font-medium transition-colors ${
                  filter === "missed"
                    ? "bg-[#2c2316] text-white shadow-sm"
                    : "bg-[#f0ece4] text-[#8c7e6e] hover:bg-[#e0d8ca]"
                }`}
              >
                Missed
              </button>
            </div>

            {/* Loading */}
            {isLoading && (
              <div className="divide-y divide-[#e0d8ca]/60 overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                {[...Array(5)].map((_, i) => (
                  <div key={i} className="flex items-center gap-3 px-4 py-3">
                    <div className="h-9 w-9 animate-pulse rounded-full bg-[#ece6da]/60" />
                    <div className="flex-1 space-y-1.5">
                      <div className="h-3 w-32 animate-pulse rounded bg-[#ece6da]/60" />
                      <div className="h-2.5 w-24 animate-pulse rounded bg-[#ece6da]/40" />
                    </div>
                    <div className="space-y-1.5 text-right">
                      <div className="ml-auto h-4 w-14 animate-pulse rounded-full bg-[#ece6da]/60" />
                      <div className="ml-auto h-2.5 w-10 animate-pulse rounded bg-[#ece6da]/40" />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Error */}
            {isError && (
              <div className="rounded-2xl border-[1.5px] border-[#e8c8b8] bg-[#fdf5f0] px-5 py-4">
                <p className="text-sm font-medium text-[#b83d2e]">
                  Unable to load call history. Try again.
                </p>
                <button
                  onClick={() => refetch()}
                  className="mt-2 text-sm font-medium text-[#b83d2e] underline"
                >
                  Retry
                </button>
              </div>
            )}

            {/* Empty State */}
            {data && data.calls.length === 0 && (
              <div className="rounded-2xl border-[1.5px] border-dashed border-[#e0d8ca] bg-[#fdfcf9] py-12 text-center shadow-sm">
                <p className="text-sm text-[#b0a494]">
                  No calls found for this period
                </p>
              </div>
            )}

            {/* Call List */}
            {visibleCalls.length > 0 && (
              <div className="divide-y divide-[#e0d8ca]/60 overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm">
                {visibleCalls.map((call) => (
                  <CallRow key={call.id} call={call} />
                ))}
              </div>
            )}

            {/* Load More */}
            {hasMore && (
              <div className="mt-4 text-center">
                <button
                  onClick={() => setVisibleCount((c) => c + PAGE_SIZE)}
                  className="rounded-lg bg-[#f0ece4] px-6 py-2 text-sm font-medium text-[#2c2316] transition-colors hover:bg-[#e0d8ca]"
                >
                  Load more
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
