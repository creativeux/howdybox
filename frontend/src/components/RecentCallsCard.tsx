import { Link } from "react-router-dom";
import { useCallLog } from "../hooks/useCallLog";
import { CallRow } from "./CallRow";

export function RecentCallsCard() {
  const { data, isLoading, isError, refetch } = useCallLog();
  const recentCalls = data?.calls.slice(0, 5) ?? [];

  return (
    <div className="group relative overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm transition-shadow hover:shadow-md">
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
            {recentCalls.map((call, i) => (
              <CallRow
                key={call.id}
                call={call}
                animationDelay={`${i * 60}ms`}
              />
            ))}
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
    </div>
  );
}
