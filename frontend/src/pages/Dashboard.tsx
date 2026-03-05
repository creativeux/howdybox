import { DiagnosticsCard } from "../components/DiagnosticsCard";
import { RecentCallsCard } from "../components/RecentCallsCard";
import { useBalance } from "../hooks/useBalance";
import { useHealth } from "../hooks/useHealth";

function CardShell({
  accentFrom,
  accentVia,
  accentTo,
  children,
}: {
  accentFrom: string;
  accentVia: string;
  accentTo: string;
  children: React.ReactNode;
}) {
  return (
    <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm transition-shadow hover:shadow-md">
      <div
        className="h-1"
        style={{
          background: `linear-gradient(to right, ${accentFrom}, ${accentVia}, ${accentTo})`,
        }}
      />
      <div className="p-6">{children}</div>
    </div>
  );
}

export function Dashboard() {
  const health = useHealth();
  const balance = useBalance();

  return (
    <div
      className="min-h-screen bg-gray-50 p-8"
      style={{ fontFamily: "'DM Sans', system-ui, sans-serif" }}
    >
      <header className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-gray-900">
          Dashboard
        </h1>
        <p className="mt-1 text-sm text-gray-400">
          System overview and recent activity
        </p>
      </header>

      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        {/* System Health */}
        <CardShell accentFrom="#34d399" accentVia="#10b981" accentTo="#059669">
          <h2 className="mb-5 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
            System Health
          </h2>

          {health.isLoading && (
            <div className="space-y-3">
              {[...Array(2)].map((_, i) => (
                <div key={i} className="flex items-center gap-2.5">
                  <div className="h-2.5 w-2.5 animate-pulse rounded-full bg-gray-200" />
                  <div className="h-3 w-32 animate-pulse rounded bg-gray-100" />
                </div>
              ))}
            </div>
          )}

          {health.isError && (
            <div className="rounded-lg border border-red-100 bg-red-50/60 px-4 py-3">
              <p className="text-sm font-medium text-red-700">
                Unable to reach backend
              </p>
            </div>
          )}

          {health.data && (
            <div className="space-y-3">
              <div className="flex items-center gap-2.5">
                <span
                  className={`h-2.5 w-2.5 rounded-full shadow-sm ${
                    health.data.status === "ok"
                      ? "bg-emerald-500"
                      : "bg-red-500"
                  }`}
                />
                <span className="text-sm font-medium text-gray-900">API</span>
                <span
                  className={`ml-auto rounded-full px-2 py-0.5 text-[0.65rem] font-medium ${
                    health.data.status === "ok"
                      ? "bg-emerald-50 text-emerald-700"
                      : "bg-red-50 text-red-700"
                  }`}
                >
                  {health.data.status === "ok" ? "Healthy" : health.data.status}
                </span>
              </div>
              <div className="flex items-center gap-2.5">
                <span
                  className={`h-2.5 w-2.5 rounded-full shadow-sm ${
                    health.data.database === "connected"
                      ? "bg-emerald-500"
                      : "bg-red-500"
                  }`}
                />
                <span className="text-sm font-medium text-gray-900">
                  Database
                </span>
                <span
                  className={`ml-auto rounded-full px-2 py-0.5 text-[0.65rem] font-medium ${
                    health.data.database === "connected"
                      ? "bg-emerald-50 text-emerald-700"
                      : "bg-red-50 text-red-700"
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
        <CardShell accentFrom="#818cf8" accentVia="#6366f1" accentTo="#4f46e5">
          <h2 className="mb-5 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
            VoIP.ms Balance
          </h2>

          {balance.isLoading && (
            <div className="space-y-3">
              <div className="h-8 w-28 animate-pulse rounded bg-gray-100" />
              <div className="h-3 w-40 animate-pulse rounded bg-gray-50" />
            </div>
          )}

          {balance.isError && (
            <div className="rounded-lg border border-red-100 bg-red-50/60 px-4 py-3">
              <p className="text-sm font-medium text-red-700">
                Unable to fetch balance
              </p>
            </div>
          )}

          {balance.data && (
            <div className="space-y-3">
              <p
                className="text-3xl font-bold tabular-nums tracking-tight text-gray-900"
                style={{ fontFamily: "'JetBrains Mono', monospace" }}
              >
                ${balance.data.current_balance}
              </p>
              <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-500">
                <span className="inline-flex items-center gap-1">
                  <span className="h-1 w-1 rounded-full bg-emerald-400" />
                  {balance.data.calls_in_progress} in progress
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-1 w-1 rounded-full bg-gray-300" />
                  {balance.data.calls_total} total
                </span>
              </div>
              <p className="text-xs text-gray-400">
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
  );
}
