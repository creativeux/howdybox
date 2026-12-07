import { phoneHealth, type PhoneHealth } from "../utils/phoneHealth";
import { ringStatus, type RingStatus } from "../utils/schedule";
import type { ControlsStatusResponse } from "../types/parental-controls";
import { useAuth } from "./useAuth";
import { useBalance } from "./useBalance";
import { useDiagnostics } from "./useDiagnostics";
import { useEditionContext } from "./useEditionContext";
import { useHealth } from "./useHealth";
import { useParentalControls } from "./useParentalControls";
import { useSelectedPhone } from "./useSelectedPhone";

export interface PhoneHealthResult {
  health: PhoneHealth;
  ring: RingStatus;
  /** The selected phone's controls; `undefined` when off or still loading. */
  controls: ControlsStatusResponse | undefined;
  /** `false` when not registered, `null` when not known. */
  connected: boolean | null;
  /** Incoming calls have no route to the phone. */
  callsUnreachable: boolean;
  /** When the phone was last checked (ISO), if it has been. */
  checkedAt: string | undefined;
  isChecking: boolean;
  /** Ask everything again. */
  recheck: () => void;
}

/**
 * Everything the app knows about whether the selected phone works, reduced
 * to one state. Drives Home's health line, the header's attention pill and
 * the plain-words checks under Help.
 */
export function usePhoneHealth(): PhoneHealthResult {
  const { user } = useAuth();
  const { selectedDid } = useSelectedPhone();
  const { isDedicatedTenancy } = useEditionContext();
  const hasPhone = Boolean(user?.has_provider_connection && selectedDid);

  const server = useHealth();
  const diagnostics = useDiagnostics(selectedDid, hasPhone);
  const controlsQuery = useParentalControls(
    hasPhone ? (selectedDid ?? "") : "",
  );
  // The carrier balance belongs to the household only when the account does.
  const balance = useBalance(hasPhone && isDedicatedTenancy);

  const controls = controlsQuery.data;
  const ring = ringStatus(
    controls?.enabled ? controls.schedules : [],
    controls?.timezone,
  );

  const registrations = diagnostics.data?.sip_registrations ?? [];
  const connected = !diagnostics.data
    ? null
    : registrations.some((r) => r.status === "registered")
      ? true
      : registrations.some((r) => r.status === "not_registered")
        ? false
        : null;
  const callsUnreachable =
    diagnostics.data?.did_routing?.routing_mode === "unreachable";

  const isChecking =
    server.isLoading ||
    (hasPhone && (diagnostics.isLoading || controlsQuery.isLoading));

  const health = phoneHealth({
    isChecking,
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
    connected,
    callsUnreachable,
    checkedAt: diagnostics.data?.checked_at,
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
