import { Link } from "react-router-dom";
import { RegistrationStatus } from "../api/generated/models";
import { useDiagnostics } from "../hooks/useDiagnostics";
import type { RoutingMode } from "../types/diagnostics";

type DotColor = "green" | "red" | "yellow";

const DOT_COLORS: Record<DotColor, { bg: string; ring: string }> = {
  green: {
    bg: "bg-[#2d7a4f]",
    ring: "shadow-[0_0_0_3px_rgba(45,122,79,0.15)]",
  },
  red: {
    bg: "bg-[#b83d2e]",
    ring: "shadow-[0_0_0_3px_rgba(184,61,46,0.15)]",
  },
  yellow: {
    bg: "bg-[#c27d0e]",
    ring: "shadow-[0_0_0_3px_rgba(194,125,14,0.15)]",
  },
};

const STRIP_COLORS: Record<DotColor, string> = {
  green: "bg-[#2d7a4f]",
  red: "bg-[#b83d2e]",
  yellow: "bg-[#c27d0e]",
};

function StatusDot({
  color,
  pulse = false,
}: {
  color: DotColor;
  pulse?: boolean;
}) {
  const { bg, ring } = DOT_COLORS[color];
  return (
    <span
      className={`mt-[3px] inline-block h-3 w-3 flex-shrink-0 rounded-full ${bg} ${ring} ${
        pulse && color === "green" ? "status-dot-pulse" : ""
      }`}
    />
  );
}

function sipDotColor(status: string | undefined): DotColor {
  if (status === RegistrationStatus.registered) return "green";
  if (status === RegistrationStatus.not_registered) return "red";
  return "yellow";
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
): DotColor {
  if (routingMode === "unreachable") return "red";
  if (routingMode === "time_conditioned")
    return inActiveWindow === false ? "yellow" : "green";
  if (routingMode === "filtered_only") return "green";
  return isActive ? "green" : "red";
}

function didRoutingDotColor(
  routingMode?: RoutingMode,
  inActiveWindow?: boolean,
): DotColor {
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

/** Derive overall health from all status signals. */
function overallHealth(data: {
  sip_registrations?: { status: string }[];
  sub_account?: { is_active: boolean } | null;
  did_routing?: {
    routing_mode?: RoutingMode;
    routes_to_sub_account: boolean;
  } | null;
  parental_controls?: { in_active_window?: boolean } | null;
}): DotColor {
  const sipOk = data.sip_registrations?.some(
    (r) => r.status === RegistrationStatus.registered,
  );
  if (!sipOk) return "red";

  const rm = data.did_routing?.routing_mode;
  if (rm === "unreachable") return "red";
  if (
    rm === "time_conditioned" &&
    data.parental_controls?.in_active_window === false
  )
    return "yellow";
  if (rm === "filtered_only") return "yellow";

  return "green";
}

export function DiagnosticsCard() {
  const { data, isLoading, isError, refetch } = useDiagnostics();

  const health: DotColor = data ? overallHealth(data) : "yellow";

  return (
    <div className="hb-card flex flex-col overflow-hidden rounded-2xl border-[1.5px] border-[#e0d8ca] bg-[#fdfcf9] font-sans shadow-sm transition-shadow hover:shadow-md">
      {/* Dynamic accent strip — reflects overall health */}
      <div
        className={`h-1 transition-colors duration-500 ${
          isLoading ? "bg-[#e0d8ca]" : STRIP_COLORS[health]
        }`}
      />

      <div className="flex-1 p-6">
        <div className="mb-5 flex items-center gap-2">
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
              <div key={i} className="flex items-start gap-3">
                <div className="mt-[3px] h-3 w-3 animate-pulse rounded-full bg-[#e0d8ca]" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3.5 w-36 animate-pulse rounded bg-[#ece6da]/60" />
                  <div className="h-3 w-24 animate-pulse rounded bg-[#ece6da]/40" />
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
                className="diag-row flex items-start gap-3"
                style={{ animationDelay: `${i * 60}ms` }}
              >
                <StatusDot
                  color={sipDotColor(reg.status)}
                  pulse={reg.status === RegistrationStatus.registered}
                />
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
              <div
                className="diag-row flex items-start gap-3"
                style={{
                  animationDelay: `${(data.sip_registrations?.length ?? 0) * 60 + 60}ms`,
                }}
              >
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
              <div
                className="diag-row flex items-start gap-3"
                style={{
                  animationDelay: `${(data.sip_registrations?.length ?? 0) * 60 + 120}ms`,
                }}
              >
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

        {/* Parental Controls badge */}
        {data?.parental_controls?.enabled && (
          <div className="mt-5 flex items-center gap-2 rounded-lg border border-[#e8d9b5] bg-gradient-to-r from-[#fdf8ee] to-[#faf5e8] px-3.5 py-2">
            <svg
              className="h-3.5 w-3.5 flex-shrink-0 text-[#c27d0e]"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z"
              />
            </svg>
            <span className="text-xs font-semibold tracking-wide text-[#a06a0c]">
              Parental Controls Active
            </span>
            {data.parental_controls.contact_count > 0 && (
              <span className="ml-auto rounded-full bg-[#c27d0e]/10 px-2 py-0.5 text-[10px] font-medium tabular-nums text-[#c27d0e]">
                {data.parental_controls.contact_count}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="flex items-center justify-between border-t border-[#e0d8ca] bg-[#faf7f2] px-6 py-3">
        <button
          type="button"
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
          to="/diagnostic?trigger=true"
          className="inline-flex items-center gap-1 text-xs font-semibold text-[#2c2316] transition-colors hover:text-[#c27d0e]"
        >
          Full Diagnostic
          <svg
            className="h-3 w-3"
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
