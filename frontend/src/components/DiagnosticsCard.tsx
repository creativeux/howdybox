import { Link } from "react-router-dom";
import { RegistrationStatus } from "../api/generated/models";
import { useDiagnostics } from "../hooks/useDiagnostics";
import type { RoutingMode } from "../types/diagnostics";

function StatusDot({ color }: { color: "green" | "red" | "yellow" }) {
  const classes: Record<string, string> = {
    green: "bg-[#2d7a4f]",
    red: "bg-[#b83d2e]",
    yellow: "bg-[#c27d0e]",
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

function subAccountDotColor(
  isActive: boolean,
  routingMode?: RoutingMode,
  inActiveWindow?: boolean,
): "green" | "red" | "yellow" {
  if (routingMode === "unreachable") return "red";
  if (routingMode === "time_conditioned")
    return inActiveWindow === false ? "yellow" : "green";
  if (routingMode === "filtered_only") return "green";
  return isActive ? "green" : "red";
}

function didRoutingDotColor(
  routingMode?: RoutingMode,
  inActiveWindow?: boolean,
): "green" | "red" | "yellow" {
  if (routingMode === "direct") return "green";
  if (routingMode === "time_conditioned")
    return inActiveWindow === false ? "yellow" : "green";
  if (routingMode === "filtered_only") return "yellow";
  return "red";
}

function routingModeLabel(
  routingMode?: RoutingMode,
  inActiveWindow?: boolean,
): string | null {
  if (routingMode === "time_conditioned") {
    if (inActiveWindow === false) return "Outside scheduled hours";
    return "Active during scheduled hours";
  }
  if (routingMode === "filtered_only") return "Allowed contacts only";
  return null;
}

export function DiagnosticsCard() {
  const { data, isLoading, isError, dataUpdatedAt, refetch } = useDiagnostics();

  return (
    <div className="hb-card flex flex-col overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] font-sans shadow-sm transition-shadow hover:shadow-md">
      {/* Warm amber accent strip */}
      <div className="h-1 bg-[#c27d0e]" />

      <div className="flex-1 p-6">
        <div className="mb-5 flex items-center gap-2">
          {/* Signal bars icon */}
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
                d="M9.348 14.652a3.75 3.75 0 010-5.304m5.304 0a3.75 3.75 0 010 5.304m-7.425 2.121a6.75 6.75 0 010-9.546m9.546 0a6.75 6.75 0 010 9.546M5.106 18.894c-3.808-3.807-3.808-9.98 0-13.788m13.788 0c3.808 3.807 3.808 9.98 0 13.788M12 12h.008v.008H12V12zm.375 0a.375.375 0 11-.75 0 .375.375 0 01.75 0z"
              />
            </svg>
          </div>
          <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#8c7e6e]">
            Phone Status
          </h2>
        </div>

        {isLoading && (
          <div className="space-y-4">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="flex items-start gap-2.5">
                <div className="mt-0.5 h-2.5 w-2.5 animate-pulse rounded-full bg-[#e0d8ca]" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3 w-36 animate-pulse rounded bg-[#ece6da]/60" />
                  <div className="h-2.5 w-24 animate-pulse rounded bg-[#ece6da]/40" />
                </div>
              </div>
            ))}
          </div>
        )}

        {isError && (
          <div className="rounded-lg border border-[#e8c8b8] bg-[#fdf5f0] px-4 py-3">
            <p className="text-sm font-medium text-[#b83d2e]">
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
                  <p className="text-sm font-medium text-[#2c2316]">
                    SIP Registration &middot; {sipStatusLabel(reg.status)}
                  </p>
                  {(reg.server_name || reg.register_ip) && (
                    <p className="font-mono text-[0.7rem] text-[#8c7e6e]">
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
                  color={subAccountDotColor(
                    data.sub_account.is_active,
                    data.did_routing?.routing_mode,
                    data.parental_controls?.in_active_window,
                  )}
                />
                <div>
                  <p className="text-sm font-medium text-[#2c2316]">
                    Sub-account &middot;{" "}
                    <span className="font-mono text-[0.8em]">
                      {data.sub_account.account}
                    </span>
                  </p>
                  <p className="text-xs text-[#8c7e6e]">
                    {data.sub_account.description} &middot;{" "}
                    <span
                      className={
                        data.sub_account.is_active
                          ? "text-[#2d7a4f]"
                          : "text-[#b83d2e]"
                      }
                    >
                      {data.sub_account.is_active ? "Active" : "Inactive"}
                    </span>
                  </p>
                  {data.sub_account.pop_servers &&
                    data.sub_account.pop_servers.length > 0 && (
                      <p className="text-xs text-[#8c7e6e]">
                        POP: {data.sub_account.pop_servers.join(", ")}
                      </p>
                    )}
                  {(data.sub_account.nat ||
                    data.sub_account.allowed_codecs ||
                    data.sub_account.internal_dialtime) && (
                    <p className="text-xs text-[#8c7e6e]">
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
                  color={didRoutingDotColor(
                    data.did_routing.routing_mode,
                    data.parental_controls?.in_active_window,
                  )}
                />
                <div>
                  <p className="text-sm font-medium text-[#2c2316]">
                    DID Routing &middot;{" "}
                    <span className="font-mono text-[0.8em]">
                      {data.did_routing.did}
                    </span>
                  </p>
                  <p className="text-xs text-[#8c7e6e]">
                    &rarr; {data.did_routing.routing_target}{" "}
                    {data.did_routing.routes_to_sub_account
                      ? "\u2713"
                      : "\u2717"}
                  </p>
                  {routingModeLabel(
                    data.did_routing.routing_mode,
                    data.parental_controls?.in_active_window,
                  ) && (
                    <p className="text-xs text-[#c27d0e]">
                      {routingModeLabel(
                        data.did_routing.routing_mode,
                        data.parental_controls?.in_active_window,
                      )}
                      {data.did_routing.routing_mode === "filtered_only" &&
                        data.parental_controls &&
                        ` (${data.parental_controls.contact_count} contacts)`}
                    </p>
                  )}
                  {data.did_routing.routing_mode === "time_conditioned" &&
                    data.parental_controls?.schedules &&
                    data.parental_controls.schedules.length > 0 && (
                      <p className="text-xs text-[#8c7e6e]">
                        {data.parental_controls.schedules
                          .map(
                            (s) =>
                              `${s.schedule_type}: ${s.active_start}\u2013${s.active_end}`,
                          )
                          .join(" \u00b7 ")}
                      </p>
                    )}
                  {data.did_routing.pop_server && (
                    <p className="text-xs text-[#8c7e6e]">
                      POP: {data.did_routing.pop_server}
                    </p>
                  )}
                  {(data.did_routing.failover_busy ||
                    data.did_routing.failover_unreachable ||
                    data.did_routing.failover_noanswer) && (
                    <p className="text-xs text-[#8c7e6e]">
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
                    <p className="text-xs text-[#8c7e6e]">
                      Dial time: {data.did_routing.dialtime}s
                    </p>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {data?.parental_controls?.enabled && (
          <div className="mt-4 flex items-center gap-1.5 rounded-md border border-[#e0d8ca] bg-[#faf7f2] px-3 py-1.5">
            <span className="text-xs font-medium text-[#c27d0e]">
              Parental Controls Active
            </span>
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="flex items-center justify-between border-t border-[#e0d8ca] bg-[#faf7f2] px-6 py-3">
        <p className="text-xs text-[#b0a494]">
          Last checked{" "}
          {dataUpdatedAt
            ? timeAgo(new Date(dataUpdatedAt).toISOString())
            : "never"}
        </p>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => refetch()}
            className="inline-flex items-center gap-1 text-xs font-medium text-[#8c7e6e] transition-colors hover:text-[#2c2316]"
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
          <div className="h-3 w-px bg-[#e0d8ca]" />
          <Link
            to="/diagnostic"
            className="inline-flex items-center gap-1 text-xs font-medium text-[#8c7e6e] transition-colors hover:text-[#2c2316]"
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
