import { useBalance } from "../hooks/useBalance";
import { useHealth } from "../hooks/useHealth";

export function Dashboard() {
  const health = useHealth();
  const balance = useBalance();

  return (
    <div className="min-h-screen bg-gray-50 p-8">
      <header className="mb-8">
        <h1 className="text-3xl font-bold text-gray-900">HowdyBox</h1>
        <p className="text-gray-500">Phone management dashboard</p>
      </header>

      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        {/* System Health */}
        <div className="rounded-lg border border-gray-200 bg-white p-6 shadow-sm">
          <h2 className="mb-4 text-sm font-medium text-gray-500 uppercase tracking-wide">
            System Health
          </h2>
          {health.isLoading && (
            <p className="text-gray-400">Checking...</p>
          )}
          {health.isError && (
            <p className="text-red-600">Unable to reach backend</p>
          )}
          {health.data && (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <span
                  className={`h-2.5 w-2.5 rounded-full ${
                    health.data.status === "ok"
                      ? "bg-green-500"
                      : "bg-red-500"
                  }`}
                />
                <span className="text-gray-900">
                  API: {health.data.status}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <span
                  className={`h-2.5 w-2.5 rounded-full ${
                    health.data.database === "connected"
                      ? "bg-green-500"
                      : "bg-red-500"
                  }`}
                />
                <span className="text-gray-900">
                  Database: {health.data.database}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Account Balance */}
        <div className="rounded-lg border border-gray-200 bg-white p-6 shadow-sm">
          <h2 className="mb-4 text-sm font-medium text-gray-500 uppercase tracking-wide">
            VoIP.ms Balance
          </h2>
          {balance.isLoading && (
            <p className="text-gray-400">Loading...</p>
          )}
          {balance.isError && (
            <p className="text-red-600">
              Unable to fetch balance
            </p>
          )}
          {balance.data && (
            <div className="space-y-2">
              <p className="text-3xl font-semibold text-gray-900">
                ${balance.data.current_balance}
              </p>
              <p className="text-sm text-gray-500">
                {balance.data.calls_in_progress} calls in progress
                &middot; {balance.data.calls_total} total
              </p>
              <p className="text-sm text-gray-500">
                Time played: {balance.data.time_played}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
