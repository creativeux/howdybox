import { DiagnosticsCard } from "../components/DiagnosticsCard";
import { RecentCallsCard } from "../components/RecentCallsCard";
import { SetupRequired } from "../components/SetupRequired";
import { useAuth } from "../hooks/useAuth";
import { useBalance } from "../hooks/useBalance";
import { useHealth } from "../hooks/useHealth";
import { useSelectedPhone } from "../hooks/useSelectedPhone";

export function Dashboard() {
  const { user } = useAuth();
  const hasCredentials = user?.has_provider_connection ?? false;
  const health = useHealth();
  const balance = useBalance(hasCredentials);
  const { selectedDid } = useSelectedPhone();

  const allHealthy =
    hasCredentials &&
    health.data?.status === "ok" &&
    health.data?.database === "connected" &&
    health.data?.provider === "reachable";

  return (
    <div className="relative font-sans">
      {/* Dot-grid texture */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative p-8">
        {/* Page header: title left, balance right */}
        <header className="mb-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
                Dashboard
              </h1>
              <p className="mt-1 text-sm text-[#8c7e6e]">
                System overview and recent activity
              </p>
            </div>

            {/* Balance — compact header display (only when account connected) */}
            {hasCredentials && (
              <div className="flex items-center gap-2 text-right">
                {balance.isLoading && (
                  <div className="h-6 w-20 animate-pulse rounded bg-[#ece6da]/60" />
                )}
                {balance.isError && (
                  <span className="text-xs font-medium text-[#b83d2e]">
                    Balance unavailable
                  </span>
                )}
                {balance.data && (
                  <>
                    <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-[#b0a494]">
                      Balance
                    </span>
                    <span className="rounded-lg border border-[#e0d8ca] bg-[#fdfcf9] px-3 py-1 font-mono text-lg font-bold tabular-nums tracking-tight text-[#2c2316] shadow-sm">
                      ${balance.data.current_balance}
                    </span>
                  </>
                )}
              </div>
            )}
          </div>

          <div className="mt-3 flex items-center gap-2">
            <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </header>

        {/* System health bar */}
        <div className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-[#e0d8ca]/80 bg-[#fdfcf9]/60 px-4 py-2.5 backdrop-blur-sm">
          {health.isLoading && (
            <div className="flex items-center gap-2">
              <div className="h-2 w-2 animate-pulse rounded-full bg-[#e0d8ca]" />
              <span className="text-xs text-[#b0a494]">Checking systems…</span>
            </div>
          )}

          {health.isError && (
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-[#b83d2e]" />
              <span className="text-xs font-medium text-[#b83d2e]">
                Unable to reach backend
              </span>
            </div>
          )}

          {health.data && (
            <>
              <div className="hidden items-center gap-3 sm:flex">
                <span
                  className={`h-2 w-2 flex-shrink-0 rounded-full ${
                    allHealthy ? "bg-[#2d7a4f]" : "bg-[#b83d2e]"
                  }`}
                />
                <span
                  className={`text-xs font-medium ${
                    allHealthy ? "text-[#2d7a4f]" : "text-[#b83d2e]"
                  }`}
                >
                  {allHealthy
                    ? "All systems operational"
                    : "System issues detected"}
                </span>
                <div className="h-3 w-px bg-[#e0d8ca]" />
              </div>

              <div className="flex items-center gap-3">
                {/* API status */}
                <span className="flex items-center gap-1.5 text-xs text-[#8c7e6e]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      health.data.status === "ok"
                        ? "bg-[#2d7a4f]"
                        : "bg-[#b83d2e]"
                    }`}
                  />
                  API
                </span>

                {/* Database status */}
                <span className="flex items-center gap-1.5 text-xs text-[#8c7e6e]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      health.data.database === "connected"
                        ? "bg-[#2d7a4f]"
                        : "bg-[#b83d2e]"
                    }`}
                  />
                  Database
                </span>

                {/* VoIP.ms status */}
                <span className="flex items-center gap-1.5 text-xs text-[#8c7e6e]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      hasCredentials && health.data.provider === "reachable"
                        ? "bg-[#2d7a4f]"
                        : "bg-[#b83d2e]"
                    }`}
                  />
                  VoIP.ms
                </span>
              </div>
            </>
          )}
        </div>

        {/* Main content */}
        {hasCredentials ? (
          <div className="grid gap-6 sm:grid-cols-2">
            <RecentCallsCard did={selectedDid} />
            <DiagnosticsCard did={selectedDid} />
          </div>
        ) : (
          <SetupRequired />
        )}
      </div>
    </div>
  );
}
