import { useState } from "react";
import { useCallLog, type CallRecord } from "../hooks/useCallLog";
import { formatPhoneNumber } from "../utils/phone";

const PAGE_SIZE = 25;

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

function dispositionColor(disposition: CallRecord["disposition"]): string {
  switch (disposition) {
    case "answered":
      return "text-green-600";
    case "missed":
      return "text-red-600";
    default:
      return "text-gray-500";
  }
}

function dispositionLabel(disposition: CallRecord["disposition"]): string {
  return disposition.charAt(0).toUpperCase() + disposition.slice(1);
}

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
        <h1 className="text-2xl font-bold text-gray-900">Call Log</h1>
        <div className="flex items-center gap-2">
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="rounded border border-gray-300 px-3 py-1.5 text-sm"
            aria-label="Start date"
          />
          <span className="text-gray-400">to</span>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="rounded border border-gray-300 px-3 py-1.5 text-sm"
            aria-label="End date"
          />
        </div>
      </div>

      {/* Stats Bar */}
      {data && (
        <div className="mb-6 grid gap-4 sm:grid-cols-3">
          <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
            <p className="text-3xl font-semibold text-gray-900">
              {data.stats.total_calls}
            </p>
            <p className="text-sm text-gray-500">calls</p>
          </div>
          <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
            <p className="text-3xl font-semibold text-gray-900">
              {data.stats.total_talk_display}
            </p>
            <p className="text-sm text-gray-500">talk time</p>
          </div>
          <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
            <p className="text-3xl font-semibold text-red-600">
              {data.stats.missed_calls}
            </p>
            <p className="text-sm text-gray-500">missed</p>
          </div>
        </div>
      )}

      {/* Filter Tabs */}
      <div className="mb-4 flex gap-2">
        <button
          onClick={() => {
            setFilter("all");
            setVisibleCount(PAGE_SIZE);
          }}
          className={`rounded-full px-4 py-1.5 text-sm font-medium ${
            filter === "all"
              ? "bg-gray-900 text-white"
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
          className={`rounded-full px-4 py-1.5 text-sm font-medium ${
            filter === "missed"
              ? "bg-gray-900 text-white"
              : "bg-gray-100 text-gray-600 hover:bg-gray-200"
          }`}
        >
          Missed
        </button>
      </div>

      {/* Loading */}
      {isLoading && <p className="text-gray-400">Loading call history...</p>}

      {/* Error */}
      {isError && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4">
          <p className="text-red-700">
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
        <p className="text-gray-500">No calls found for this period</p>
      )}

      {/* Call List */}
      {visibleCalls.length > 0 && (
        <div className="divide-y divide-gray-100 rounded-lg border border-gray-200 bg-white shadow-sm">
          {visibleCalls.map((call) => (
            <div
              key={call.id}
              className="flex items-center justify-between px-4 py-3"
            >
              <div className="flex items-center gap-3">
                <span
                  className="text-lg"
                  title={
                    call.direction === "incoming" ? "Incoming" : "Outgoing"
                  }
                >
                  {call.direction === "incoming" ? "↙" : "↗"}
                </span>
                <div>
                  <p className="font-medium text-gray-900">
                    {formatPhoneNumber(call.phone_number)}
                  </p>
                  {call.caller_id && (
                    <p className="text-sm text-gray-400">
                      {call.contact_name ?? call.caller_id}
                    </p>
                  )}
                </div>
              </div>
              <div className="text-right">
                <p className="text-sm text-gray-700">
                  {call.duration_seconds > 0 ? call.duration_display : "—"}
                  <span className="ml-3 text-gray-400" title={call.date}>
                    {relativeTime(call.date)}
                  </span>
                </p>
                <p
                  className={`text-xs font-medium ${dispositionColor(call.disposition)}`}
                >
                  {dispositionLabel(call.disposition)}
                </p>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Load More */}
      {hasMore && (
        <div className="mt-4 text-center">
          <button
            onClick={() => setVisibleCount((c) => c + PAGE_SIZE)}
            className="rounded bg-gray-100 px-6 py-2 text-sm font-medium text-gray-700 hover:bg-gray-200"
          >
            Load more
          </button>
        </div>
      )}
    </div>
  );
}
