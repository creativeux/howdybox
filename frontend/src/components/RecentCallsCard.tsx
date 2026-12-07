import { Link } from "react-router-dom";
import { useCallLog } from "../hooks/useCallLog";
import { CallRow } from "./CallRow";

export function RecentCallsCard({ did }: { did?: string }) {
  const { data, isLoading, isError, refetch } = useCallLog(did ? { did } : {});
  const recentCalls = data?.calls.slice(0, 5) ?? [];

  return (
    <div className="legacy-card group relative overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm transition-shadow hover:shadow-md">
      {/* Warm amber accent strip */}
      <div className="h-1 bg-[#c27d0e]" />

      <div className="p-6">
        <div className="mb-5 flex items-center justify-between">
          <div className="flex items-center gap-2">
            {/* Phone receiver icon */}
            <div className="flex h-5 w-5 items-center justify-center">
              <svg
                className="h-4 w-4 text-[#8c7e6e]"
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
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
              Recent Calls
            </h2>
          </div>
          {data && (
            <span className="rounded-full bg-[#f0ece4] px-2 py-0.5 text-xs font-medium tabular-nums text-[#8c7e6e]">
              {data.calls.length}
            </span>
          )}
        </div>

        {isLoading && (
          <div className="flex flex-col gap-3">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="flex items-center gap-3">
                <div className="h-8 w-8 animate-pulse rounded-full bg-[#ece6da]/60" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3 w-24 animate-pulse rounded bg-[#ece6da]/60" />
                  <div className="h-2.5 w-16 animate-pulse rounded bg-[#ece6da]/40" />
                </div>
              </div>
            ))}
          </div>
        )}

        {isError && (
          <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-4 py-3">
            <p className="text-sm font-medium text-[#b83d2e]">
              Unable to load recent calls
            </p>
          </div>
        )}

        {data && recentCalls.length === 0 && (
          <div className="py-8 text-center">
            <p className="text-sm text-[#b0a494]">No recent calls</p>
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
      <div className="flex items-center justify-between border-t border-[#e0d8ca] bg-[#faf7f2] px-6 py-3">
        <button
          onClick={() => refetch()}
          className="inline-flex items-center gap-1 text-xs font-medium text-[#8c7e6e] transition-colors hover:text-[#2c2316]"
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
        <Link
          to="/calls"
          className="inline-flex items-center gap-1 text-xs font-semibold text-[#2c2316] transition-colors hover:text-[#c27d0e]"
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
      </div>
    </div>
  );
}
