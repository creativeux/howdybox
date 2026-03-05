import { useState } from "react";
import { useCallLog } from "../hooks/useCallLog";
import { CallRow } from "../components/CallRow";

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
  const [dateFrom, setDateFrom] = useState(defaultDateFrom);
  const [dateTo, setDateTo] = useState(today);
  const [filter, setFilter] = useState<Filter>("all");
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  const disposition = filter === "missed" ? "missed" : undefined;
  const { data, isLoading, isError, refetch } = useCallLog({
    dateFrom,
    dateTo,
    disposition,
  });

  const visibleCalls = data?.calls.slice(0, visibleCount) ?? [];
  const hasMore = data ? visibleCount < data.calls.length : false;

  return (
    <div className="min-h-screen bg-gray-50 p-8">
      {/* Header */}
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-gray-900">
            Call Log
          </h1>
          <p className="mt-1 text-sm text-gray-400">
            View and filter call history
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-sm shadow-sm transition-colors focus:border-gray-400 focus:outline-none"
            aria-label="Start date"
          />
          <span className="text-xs font-medium text-gray-400">to</span>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-sm shadow-sm transition-colors focus:border-gray-400 focus:outline-none"
            aria-label="End date"
          />
        </div>
      </div>

      {/* Stats Bar */}
      {data && (
        <div className="mb-6 grid gap-4 sm:grid-cols-3">
          <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
            <div className="h-1 bg-gradient-to-r from-emerald-400 via-emerald-500 to-teal-500" />
            <div className="p-4">
              <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-gray-900">
                {data.stats.total_calls}
              </p>
              <p className="text-xs font-medium uppercase tracking-[0.12em] text-gray-400">
                calls
              </p>
            </div>
          </div>
          <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
            <div className="h-1 bg-gradient-to-r from-blue-400 via-indigo-400 to-violet-400" />
            <div className="p-4">
              <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-gray-900">
                {data.stats.total_talk_display}
              </p>
              <p className="text-xs font-medium uppercase tracking-[0.12em] text-gray-400">
                talk time
              </p>
            </div>
          </div>
          <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
            <div className="h-1 bg-gradient-to-r from-red-400 via-rose-400 to-pink-400" />
            <div className="p-4">
              <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-red-600">
                {data.stats.missed_calls}
              </p>
              <p className="text-xs font-medium uppercase tracking-[0.12em] text-gray-400">
                missed
              </p>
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
              className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm"
            >
              <div className="h-1 animate-pulse bg-gray-200" />
              <div className="space-y-2 p-4">
                <div className="h-8 w-16 animate-pulse rounded bg-gray-100" />
                <div className="h-3 w-12 animate-pulse rounded bg-gray-50" />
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
              ? "bg-gray-800 text-white shadow-sm"
              : "bg-gray-100 text-gray-600 hover:bg-gray-200"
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
              ? "bg-gray-800 text-white shadow-sm"
              : "bg-gray-100 text-gray-600 hover:bg-gray-200"
          }`}
        >
          Missed
        </button>
      </div>

      {/* Loading */}
      {isLoading && (
        <div className="divide-y divide-gray-100 overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
          {[...Array(5)].map((_, i) => (
            <div key={i} className="flex items-center gap-3 px-4 py-3">
              <div className="h-9 w-9 animate-pulse rounded-full bg-gray-100" />
              <div className="flex-1 space-y-1.5">
                <div className="h-3 w-32 animate-pulse rounded bg-gray-100" />
                <div className="h-2.5 w-24 animate-pulse rounded bg-gray-50" />
              </div>
              <div className="space-y-1.5 text-right">
                <div className="ml-auto h-4 w-14 animate-pulse rounded-full bg-gray-100" />
                <div className="ml-auto h-2.5 w-10 animate-pulse rounded bg-gray-50" />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Error */}
      {isError && (
        <div className="rounded-xl border border-red-100 bg-red-50/60 px-5 py-4">
          <p className="text-sm font-medium text-red-700">
            Unable to load call history. Try again.
          </p>
          <button
            onClick={() => refetch()}
            className="mt-2 text-sm font-medium text-red-700 underline"
          >
            Retry
          </button>
        </div>
      )}

      {/* Empty State */}
      {data && data.calls.length === 0 && (
        <div className="rounded-xl border border-gray-200 bg-white py-12 text-center shadow-sm">
          <p className="text-sm text-gray-400">
            No calls found for this period
          </p>
        </div>
      )}

      {/* Call List */}
      {visibleCalls.length > 0 && (
        <div className="divide-y divide-gray-100 overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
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
            className="rounded-lg bg-gray-100 px-6 py-2 text-sm font-medium text-gray-700 transition-colors hover:bg-gray-200"
          >
            Load more
          </button>
        </div>
      )}
    </div>
  );
}
