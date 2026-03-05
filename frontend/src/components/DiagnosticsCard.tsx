import { RegistrationStatus } from "../api/generated/models";
import { useDiagnostics } from "../hooks/useDiagnostics";

function StatusDot({ color }: { color: "green" | "red" | "yellow" }) {
  const classes: Record<string, string> = {
    green: "bg-green-500",
    red: "bg-red-500",
    yellow: "bg-yellow-500",
  };
  return (
    <span
      className={`inline-block h-2.5 w-2.5 rounded-full ${classes[color]}`}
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
    <div className="rounded-lg border border-gray-200 bg-white p-6 shadow-sm">
      <h2 className="mb-4 text-sm font-medium uppercase tracking-wide text-gray-500">
        Phone Status
      </h2>

      {isLoading && <p className="text-gray-400">Checking...</p>}
      {isError && <p className="text-red-600">Unable to fetch diagnostics</p>}

      {data && (
        <div className="space-y-4">
          {/* SIP Registrations */}
          {data.sip_registrations?.map((reg, i) => (
            <div key={reg.server_name ?? i} className="flex items-start gap-2">
              <StatusDot color={sipDotColor(reg.status)} />
              <div>
                <p className="text-sm font-medium text-gray-900">
                  SIP Registration &middot; {sipStatusLabel(reg.status)}
                </p>
                {(reg.server_name || reg.register_ip) && (
                  <p className="text-xs text-gray-500">
                    {[
                      reg.server_name && `via ${reg.server_name}`,
                      reg.register_ip,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                )}
              </div>
            </div>
          ))}

          {/* Sub-account */}
          {data.sub_account && (
            <div className="flex items-start gap-2">
              <StatusDot color={data.sub_account.is_active ? "green" : "red"} />
              <div>
                <p className="text-sm font-medium text-gray-900">
                  Sub-account &middot; {data.sub_account.account}
                </p>
                <p className="text-xs text-gray-500">
                  {data.sub_account.description} &middot;{" "}
                  {data.sub_account.is_active ? "Active" : "Inactive"}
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
            <div className="flex items-start gap-2">
              <StatusDot
                color={data.did_routing.routes_to_sub_account ? "green" : "red"}
              />
              <div>
                <p className="text-sm font-medium text-gray-900">
                  DID Routing &middot; {data.did_routing.did}
                </p>
                <p className="text-xs text-gray-500">
                  &rarr; {data.did_routing.routing_target}{" "}
                  {data.did_routing.routes_to_sub_account ? "\u2713" : "\u2717"}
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

          {/* Footer */}
          <div className="flex items-center justify-between border-t border-gray-100 pt-3">
            <p className="text-xs text-gray-400">
              Last checked{" "}
              {dataUpdatedAt
                ? timeAgo(new Date(dataUpdatedAt).toISOString())
                : "never"}
            </p>
            <button
              type="button"
              onClick={() => refetch()}
              className="text-xs font-medium text-blue-600 hover:text-blue-800"
            >
              Refresh
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
