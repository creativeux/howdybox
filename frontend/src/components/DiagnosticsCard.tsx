import { Link } from "react-router-dom";
import { RegistrationStatus } from "../api/generated/models";
import { useDiagnostics } from "../hooks/useDiagnostics";

function StatusDot({ color }: { color: "green" | "red" | "yellow" }) {
  const classes: Record<string, string> = {
    green: "bg-emerald-500",
    red: "bg-red-500",
    yellow: "bg-amber-500",
  };
  return (
    <span
      className={`inline-block h-2.5 w-2.5 rounded-full shadow-sm ${classes[color]}`}
    />
  );
}

function sipDotColor(status: string | undefined): "green" | "red" | "yellow" {
  if (status === RegistrationStatus.registered) return "green";
  if (status === RegistrationStatus.not_registered) return "red";
  return "yellow";
}

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const seconds = Math.floor(diff / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ago`;
}

function sipStatusLabel(status: string): string {
  if (status === RegistrationStatus.registered) return "Registered";
  if (status === RegistrationStatus.not_registered) return "Not Registered";
  return "Unknown";
}

export function DiagnosticsCard() {
  const { data, isLoading, isError, dataUpdatedAt, refetch } = useDiagnostics();

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm transition-shadow hover:shadow-md font-sans">
      {/* Accent strip — warm copper */}
      <div className="h-1 bg-gradient-to-r from-orange-400 via-amber-500 to-yellow-500" />

      <div className="flex-1 p-6">
        <h2 className="mb-5 text-xs font-semibold uppercase tracking-[0.12em] text-gray-400">
          Phone Status
        </h2>

        {isLoading && (
          <div className="space-y-4">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="flex items-start gap-2.5">
                <div className="mt-0.5 h-2.5 w-2.5 animate-pulse rounded-full bg-gray-200" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3 w-36 animate-pulse rounded bg-gray-100" />
                  <div className="h-2.5 w-24 animate-pulse rounded bg-gray-50" />
                </div>
              </div>
            ))}
          </div>
        )}

        {isError && (
          <div className="rounded-lg border border-red-100 bg-red-50/60 px-4 py-3">
            <p className="text-sm font-medium text-red-700">
              Unable to fetch diagnostics
            </p>
          </div>
        )}

        {data && (
          <div className="space-y-4">
            {/* SIP Registrations */}
            {data.sip_registrations?.map((reg, i) => (
              <div
                key={reg.server_name ?? i}
                className="flex items-start gap-2.5"
              >
                <StatusDot color={sipDotColor(reg.status)} />
                <div>
                  <p className="text-sm font-medium text-gray-900">
                    SIP Registration &middot; {sipStatusLabel(reg.status)}
                  </p>
                  {(reg.server_name || reg.register_ip) && (
                    <p className="font-mono text-[0.7rem] text-gray-500">
                      {[
                        reg.server_name && `via ${reg.server_name}`,
                        reg.register_ip,
                      ]
                        .filter(Boolean)
                        .join(" \u00b7 ")}
                    </p>
                  )}
                </div>
              </div>
            ))}

            {/* Sub-account */}
            {data.sub_account && (
              <div className="flex items-start gap-2.5">
                <StatusDot
                  color={data.sub_account.is_active ? "green" : "red"}
                />
                <div>
                  <p className="text-sm font-medium text-gray-900">
                    Sub-account &middot;{" "}
                    <span className="font-mono text-[0.8em]">
                      {data.sub_account.account}
                    </span>
                  </p>
                  <p className="text-xs text-gray-500">
                    {data.sub_account.description} &middot;{" "}
                    <span
                      className={
                        data.sub_account.is_active
                          ? "text-emerald-600"
                          : "text-red-600"
                      }
                    >
                      {data.sub_account.is_active ? "Active" : "Inactive"}
                    </span>
                  </p>
                  {data.sub_account.pop_servers &&
                    data.sub_account.pop_servers.length > 0 && (
                      <p className="text-xs text-gray-500">
                        POP: {data.sub_account.pop_servers.join(", ")}
                      </p>
                    )}
                  {(data.sub_account.nat ||
                    data.sub_account.allowed_codecs ||
                    data.sub_account.internal_dialtime) && (
                    <p className="text-xs text-gray-500">
                      {[
                        data.sub_account.nat && `NAT: ${data.sub_account.nat}`,
                        data.sub_account.allowed_codecs &&
                          `Codecs: ${data.sub_account.allowed_codecs}`,
                        data.sub_account.internal_dialtime &&
                          `Dial time: ${data.sub_account.internal_dialtime}s`,
                      ]
                        .filter(Boolean)
                        .join(" \u00b7 ")}
                    </p>
                  )}
                </div>
              </div>
            )}

            {/* DID Routing */}
            {data.did_routing && (
              <div className="flex items-start gap-2.5">
                <StatusDot
                  color={
                    data.did_routing.routes_to_sub_account ? "green" : "red"
                  }
                />
                <div>
                  <p className="text-sm font-medium text-gray-900">
                    DID Routing &middot;{" "}
                    <span className="font-mono text-[0.8em]">
                      {data.did_routing.did}
                    </span>
                  </p>
                  <p className="text-xs text-gray-500">
                    &rarr; {data.did_routing.routing_target}{" "}
                    {data.did_routing.routes_to_sub_account
                      ? "\u2713"
                      : "\u2717"}
                  </p>
                  {data.did_routing.pop_server && (
                    <p className="text-xs text-gray-500">
                      POP: {data.did_routing.pop_server}
                    </p>
                  )}
                  {(data.did_routing.failover_busy ||
                    data.did_routing.failover_unreachable ||
                    data.did_routing.failover_noanswer) && (
                    <p className="text-xs text-gray-500">
                      Failover:{" "}
                      {[
                        data.did_routing.failover_busy &&
                          `busy \u2192 ${data.did_routing.failover_busy}`,
                        data.did_routing.failover_unreachable &&
                          `unreach \u2192 ${data.did_routing.failover_unreachable}`,
                        data.did_routing.failover_noanswer &&
                          `no answer \u2192 ${data.did_routing.failover_noanswer}`,
                      ]
                        .filter(Boolean)
                        .join(" \u00b7 ")}
                    </p>
                  )}
                  {data.did_routing.dialtime && (
                    <p className="text-xs text-gray-500">
                      Dial time: {data.did_routing.dialtime}s
                    </p>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="flex items-center justify-between border-t border-gray-100 bg-gray-50/40 px-6 py-3">
        <p className="text-xs text-gray-400">
          Last checked{" "}
          {dataUpdatedAt
            ? timeAgo(new Date(dataUpdatedAt).toISOString())
            : "never"}
        </p>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => refetch()}
            className="inline-flex items-center gap-1 text-xs font-medium text-gray-400 transition-colors hover:text-gray-600"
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
          <div className="h-3 w-px bg-gray-200" />
          <Link
            to="/diagnostic"
            className="inline-flex items-center gap-1 text-xs font-medium text-gray-400 transition-colors hover:text-gray-600"
          >
            Full Diagnostic
            <svg
              className="h-3 w-3"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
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
    </div>
  );
}
