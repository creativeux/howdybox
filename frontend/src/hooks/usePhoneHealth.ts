import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  AccountBalance,
  DiagnosticsResponse,
} from "../api/generated/models";
import { phoneHealth, type PhoneHealth } from "../utils/phoneHealth";
import { rulesState, type RulesState } from "../utils/rules";
import { ringStatus, type RingStatus } from "../utils/schedule";
import type { ControlsStatusResponse } from "../types/parental-controls";
import { useAuth } from "./useAuth";
import { useEditionContext } from "./useEditionContext";
import { useHealth } from "./useHealth";
import { useParentalControls } from "./useParentalControls";
import { useSelectedPhone } from "./useSelectedPhone";

export interface PhoneHealthOptions {
  /**
   * Keep checking the phone while the screen is open (Home, and Help's
   * "Check my phone"). Off by default: any other screen, and the header's
   * attention pill, reads the last check without asking the carrier again.
   */
  live?: boolean;
}

export interface PhoneHealthResult {
  health: PhoneHealth;
  ring: RingStatus;
  /** The selected phone's controls; `undefined` when off, loading or failed. */
  controls: ControlsStatusResponse | undefined;
  /** Whether the rules are known: a failed load is not "no rules". */
  rules: RulesState;
  /** `false` when not registered, `null` when not known. */
  connected: boolean | null;
  /**
   * Incoming calls have no route to the phone; `false` only when a route was
   * seen, `null` when not known.
   */
  callsUnreachable: boolean | null;
  /** When the phone was last checked (ISO), if it has been. */
  checkedAt: string | undefined;
  isChecking: boolean;
  /** Ask everything again. */
  recheck: () => void;
}

/** How often a live screen asks the carrier again. */
const LIVE_INTERVAL_MS = 60_000;
/** How long the last answer stays good for a screen that is not live. */
const CACHED_STALE_MS = 10 * 60_000;

/** A carrier-backed query: polled when live, otherwise read from the cache. */
function pacing(live: boolean) {
  return live
    ? { refetchInterval: LIVE_INTERVAL_MS, refetchIntervalInBackground: false }
    : { refetchInterval: false as const, staleTime: CACHED_STALE_MS };
}

// These two share their cache keys with `useDiagnostics` and `useBalance`,
// which always poll; here the pace depends on the screen.
function usePhoneCheck(
  did: string | undefined,
  enabled: boolean,
  live: boolean,
) {
  const params = did ? `?did=${encodeURIComponent(did)}` : "";
  return useQuery({
    queryKey: ["diagnostics", did],
    queryFn: () => apiFetch<DiagnosticsResponse>(`/api/diagnostics${params}`),
    enabled,
    ...pacing(live),
  });
}

function useCarrierBalance(enabled: boolean, live: boolean) {
  return useQuery({
    queryKey: ["balance"],
    queryFn: () => apiFetch<AccountBalance>("/api/balance"),
    enabled,
    ...pacing(live),
  });
}

/**
 * Everything the app knows about whether the selected phone works, reduced
 * to one state. Drives Home's health line, the header's attention pill and
 * the plain-words checks under Help.
 */
export function usePhoneHealth({
  live = false,
}: PhoneHealthOptions = {}): PhoneHealthResult {
  const { user } = useAuth();
  const { selectedDid, isLoading: isLoadingPhones } = useSelectedPhone();
  const { isDedicatedTenancy } = useEditionContext();
  const hasPhone = Boolean(user?.has_provider_connection && selectedDid);

  const server = useHealth();
  const diagnostics = usePhoneCheck(selectedDid, hasPhone, live);
  const controlsQuery = useParentalControls(
    hasPhone ? (selectedDid ?? "") : "",
  );
  // The carrier balance belongs to the household only when the account does.
  const balance = useCarrierBalance(hasPhone && isDedicatedTenancy, live);

  const rules = rulesState(controlsQuery);
  const controls = rules === "loaded" ? controlsQuery.data : undefined;
  const ring: RingStatus =
    rules === "failed"
      ? { kind: "unknown" }
      : ringStatus(
          controls?.enabled ? controls.schedules : [],
          controls?.timezone,
        );

  // A check that failed tells us nothing, even if an older one succeeded.
  const checked = diagnostics.isError ? undefined : diagnostics.data;
  const registrations = checked?.sip_registrations ?? [];
  const connected = !checked
    ? null
    : registrations.some((r) => r.status === "registered")
      ? true
      : registrations.some((r) => r.status === "not_registered")
        ? false
        : null;
  const callsUnreachable = checked?.did_routing
    ? checked.did_routing.routing_mode === "unreachable"
    : null;

  const isChecking =
    server.isLoading ||
    (user?.has_provider_connection === true && isLoadingPhones) ||
    (hasPhone && (diagnostics.isLoading || controlsQuery.isLoading));

  const health = phoneHealth({
    isChecking,
    hasPhone,
    serverReachable: !server.isError,
    carrierReachable: server.data ? server.data.provider === "reachable" : true,
    connected,
    callsUnreachable,
    missingEmergencyContact: Boolean(
      controls?.enabled &&
      controls.schedules.length > 0 &&
      !controls.contacts.some((c) => c.emergency),
    ),
    balance: balance.data?.current_balance ?? null,
    balanceIsLow: balance.data?.is_low,
    ring,
  });

  return {
    health,
    ring,
    controls,
    rules,
    connected,
    callsUnreachable,
    checkedAt: checked?.checked_at,
    isChecking,
    recheck: () => {
      void server.refetch();
      if (hasPhone) {
        void diagnostics.refetch();
        void controlsQuery.refetch();
      }
    },
  };
}
