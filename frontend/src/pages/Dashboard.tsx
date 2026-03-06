import { DiagnosticsCard } from "../components/DiagnosticsCard";
import { RecentCallsCard } from "../components/RecentCallsCard";
import { useBalance } from "../hooks/useBalance";
import { useHealth } from "../hooks/useHealth";

function CardShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="hb-card overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] shadow-sm transition-shadow hover:shadow-md">
      <div className="h-1 bg-[#c27d0e]" />
      <div className="p-6">{children}</div>
    </div>
  );
}

export function Dashboard() {
  const health = useHealth();
  const balance = useBalance();

  const allHealthy =
    health.data?.status === "ok" && health.data?.database === "connected";

  return (
    <div className="relative min-h-screen bg-[#f5f2ec] p-8 font-sans">
      {/* Dot-grid texture */}
      <div className="pc-texture pointer-events-none fixed inset-0 opacity-40" />

      <div className="relative">
        <header className="mb-8">
          <h1 className="text-2xl font-bold tracking-tight text-[#2c2316]">
            Dashboard
          </h1>
          <p className="mt-1 text-sm text-[#8c7e6e]">
            System overview and recent activity
          </p>
          <div className="mt-3 flex items-center gap-2">
            <div className="h-0.5 w-6 rounded-full bg-[#c27d0e]" />
            <div className="h-px flex-1 bg-[#e0d8ca]" />
          </div>
        </header>

        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {/* System Health */}
          <CardShell>
            <div className="mb-5 flex items-center gap-2">
              {/* Heart with pulse icon */}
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
                    d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12z"
                  />
                </svg>
              </div>
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
                System Health
              </h2>
            </div>

            {health.isLoading && (
              <div className="space-y-3">
                {[...Array(2)].map((_, i) => (
                  <div key={i} className="flex items-center gap-2.5">
                    <div className="h-2.5 w-2.5 animate-pulse rounded-full bg-[#e0d8ca]" />
                    <div className="h-3 w-32 animate-pulse rounded bg-[#ece6da]/60" />
                  </div>
                ))}
              </div>
            )}

            {health.isError && (
              <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-4 py-3">
                <p className="text-sm font-medium text-[#b83d2e]">
                  Unable to reach backend
                </p>
              </div>
            )}

            {health.data && (
              <div className="space-y-3">
                {/* Status banner */}
                {allHealthy ? (
                  <div
                    className="mb-3 rounded-lg border border-[#2d7a4f]/20 bg-[#2d7a4f]/10 px-3 py-2"
                    style={{
                      animationName: "fadeSlideIn",
                      animationDuration: "0.3s",
                      animationTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
                      animationFillMode: "both",
                    }}
                  >
                    <p className="text-xs font-semibold text-[#2d7a4f]">
                      All systems operational
                    </p>
                  </div>
                ) : (
                  <div
                    className="mb-3 rounded-lg border border-[#b83d2e]/20 bg-[#b83d2e]/10 px-3 py-2"
                    style={{
                      animationName: "fadeSlideIn",
                      animationDuration: "0.3s",
                      animationTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
                      animationFillMode: "both",
                    }}
                  >
                    <p className="text-xs font-semibold text-[#b83d2e]">
                      System issues detected
                    </p>
                  </div>
                )}

                <div className="flex items-center gap-2.5">
                  <span
                    className={`h-2.5 w-2.5 rounded-full shadow-sm ${
                      health.data.status === "ok"
                        ? "bg-[#2d7a4f]"
                        : "bg-[#b83d2e]"
                    }`}
                  />
                  <span className="text-sm font-medium text-[#2c2316]">
                    API
                  </span>
                  <span
                    className={`ml-auto rounded-full px-2 py-0.5 text-[0.65rem] font-medium ${
                      health.data.status === "ok"
                        ? "bg-[#2d7a4f]/10 text-[#2d7a4f]"
                        : "bg-[#b83d2e]/10 text-[#b83d2e]"
                    }`}
                  >
                    {health.data.status === "ok"
                      ? "Healthy"
                      : health.data.status}
                  </span>
                </div>
                <div className="flex items-center gap-2.5">
                  <span
                    className={`h-2.5 w-2.5 rounded-full shadow-sm ${
                      health.data.database === "connected"
                        ? "bg-[#2d7a4f]"
                        : "bg-[#b83d2e]"
                    }`}
                  />
                  <span className="text-sm font-medium text-[#2c2316]">
                    Database
                  </span>
                  <span
                    className={`ml-auto rounded-full px-2 py-0.5 text-[0.65rem] font-medium ${
                      health.data.database === "connected"
                        ? "bg-[#2d7a4f]/10 text-[#2d7a4f]"
                        : "bg-[#b83d2e]/10 text-[#b83d2e]"
                    }`}
                  >
                    {health.data.database === "connected"
                      ? "Connected"
                      : health.data.database}
                  </span>
                </div>
              </div>
            )}
          </CardShell>

          {/* Account Balance */}
          <CardShell>
            <div className="mb-5 flex items-center gap-2">
              {/* Wallet/banknote icon */}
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
                    d="M2.25 18.75a60.07 60.07 0 0115.797 2.101c.727.198 1.453-.342 1.453-1.096V18.75M3.75 4.5v.75A.75.75 0 013 6h-.75m0 0v-.375c0-.621.504-1.125 1.125-1.125H20.25M2.25 6v9m18-10.5v.75c0 .414.336.75.75.75h.75m-1.5-1.5h.375c.621 0 1.125.504 1.125 1.125v9.75c0 .621-.504 1.125-1.125 1.125h-.375m1.5-1.5H21a.75.75 0 00-.75.75v.75m0 0H3.75m0 0h-.375a1.125 1.125 0 01-1.125-1.125V15m1.5 1.5v-.75A.75.75 0 003 15h-.75M15 10.5a3 3 0 11-6 0 3 3 0 016 0zm3 0h.008v.008H18V10.5zm-12 0h.008v.008H6V10.5z"
                  />
                </svg>
              </div>
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
                VoIP.ms Balance
              </h2>
            </div>

            {balance.isLoading && (
              <div className="space-y-3">
                <div className="h-8 w-28 animate-pulse rounded bg-[#ece6da]/60" />
                <div className="h-3 w-40 animate-pulse rounded bg-[#ece6da]/40" />
              </div>
            )}

            {balance.isError && (
              <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-4 py-3">
                <p className="text-sm font-medium text-[#b83d2e]">
                  Unable to fetch balance
                </p>
              </div>
            )}

            {balance.data && (
              <div className="space-y-3">
                <p className="font-mono text-3xl font-bold tabular-nums tracking-tight text-[#2c2316]">
                  ${balance.data.current_balance}
                </p>
                <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-[#8c7e6e]">
                  <span className="inline-flex items-center gap-1">
                    <span className="h-1 w-1 rounded-full bg-[#2d7a4f]" />
                    {balance.data.calls_in_progress} in progress
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="h-1 w-1 rounded-full bg-[#b0a494]" />
                    {balance.data.calls_total} total
                  </span>
                </div>
                <p className="text-xs text-[#b0a494]">
                  Time played: {balance.data.time_played}
                </p>
              </div>
            )}
          </CardShell>

          {/* Phone Status */}
          <DiagnosticsCard />

          {/* Recent Calls */}
          <RecentCallsCard />
        </div>
      </div>
    </div>
  );
}
