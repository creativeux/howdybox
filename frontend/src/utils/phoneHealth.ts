import type { RingStatus } from "./schedule";
import { formatClock } from "./schedule";

/**
 * The one answer to "does the phone work?", chosen from everything the app
 * knows. Only the most serious thing is shown; the wording is the design
 * system's and is kept free of carrier jargon.
 */

export type PhoneHealthKind =
  | "checking"
  | "ready"
  | "quiet"
  | "server_unreachable"
  | "not_connected"
  | "calls_not_reaching"
  | "carrier_unreachable"
  | "balance_empty"
  | "no_emergency_contact"
  | "balance_low";

export type PhoneHealthTone =
  | "success"
  | "info"
  | "warning"
  | "danger"
  | "external";

export interface PhoneHealthAction {
  label: string;
  /** Where the action leads; absent when it means "check again". */
  to?: string;
}

export interface PhoneHealth {
  kind: PhoneHealthKind;
  tone: PhoneHealthTone;
  title: string;
  detail?: string;
  action?: PhoneHealthAction;
}

/** Below this the carrier balance is called low (matches the setup wizard). */
export const LOW_BALANCE = 5;

export interface PhoneHealthInputs {
  /** Nothing has answered yet. */
  isChecking: boolean;
  /** The app's own server answered. */
  serverReachable: boolean;
  /** The server could reach the phone carrier. */
  carrierReachable: boolean;
  /** Whether the adapter is registered; `null` when not known. */
  connected: boolean | null;
  /** Incoming calls have no route to the phone. */
  callsUnreachable: boolean;
  /** Controls are on, hours are set, and nobody always rings through. */
  missingEmergencyContact: boolean;
  /** Carrier balance as the API gives it; `null` when hidden or unknown. */
  balance: string | null;
  /** The server's own "low" verdict; absent from an older server. */
  balanceIsLow?: boolean;
  ring: RingStatus;
}

const HELP = "/settings/help";

export function phoneHealth(inputs: PhoneHealthInputs): PhoneHealth {
  if (!inputs.serverReachable) {
    return {
      kind: "server_unreachable",
      tone: "danger",
      title: "We can't check on your phone right now.",
      detail:
        "Your phone should still work. This is about the app, not the phone.",
      action: { label: "Try again" },
    };
  }
  if (inputs.isChecking) {
    return { kind: "checking", tone: "info", title: "Checking on your phone…" };
  }
  if (inputs.connected === false) {
    return {
      kind: "not_connected",
      tone: "danger",
      title: "The phone isn't connected.",
      detail:
        "Calls won't ring and the phone can't dial out, including 911. Your contacts, hours and call history are safe.",
      action: { label: "See how to fix it", to: HELP },
    };
  }
  if (inputs.callsUnreachable) {
    return {
      kind: "calls_not_reaching",
      tone: "danger",
      title: "Calls aren't getting through to the phone.",
      detail: "The phone can still call out, including 911.",
      action: { label: "See how to fix it", to: HELP },
    };
  }
  if (!inputs.carrierReachable) {
    return {
      kind: "carrier_unreachable",
      tone: "external",
      title: "We can't reach the phone carrier right now.",
      detail: "Calls already set up still work. You did nothing wrong.",
    };
  }
  const balance = inputs.balance === null ? NaN : Number(inputs.balance);
  if (balance <= 0) {
    return {
      kind: "balance_empty",
      tone: "danger",
      title: "Your phone carrier balance has run out.",
      detail: "Calls stop working until you add funds with your carrier.",
      action: { label: "Open Phone service", to: "/settings/service" },
    };
  }
  if (inputs.missingEmergencyContact) {
    return {
      kind: "no_emergency_contact",
      tone: "warning",
      title: "No one is set to always ring through.",
      detail:
        "Calls work during your set hours. Outside them, no one can reach the phone.",
      action: { label: "Add an emergency contact", to: "/controls" },
    };
  }
  if (inputs.balanceIsLow ?? balance < LOW_BALANCE) {
    return {
      kind: "balance_low",
      tone: "warning",
      title: "Your phone carrier balance is running low.",
      detail: "Calls work for now. They stop when the balance reaches zero.",
      action: { label: "Open Phone service", to: "/settings/service" },
    };
  }
  if (inputs.ring.kind === "quiet") {
    return {
      kind: "quiet",
      tone: "success",
      title:
        inputs.ring.until === null
          ? "Your phone is ready. It's quiet right now."
          : `Your phone is ready. It's quiet until ${formatClock(inputs.ring.until)}.`,
    };
  }
  return {
    kind: "ready",
    tone: "success",
    title: "Your phone is ready to use.",
  };
}

/** Whether a state should pull attention from any screen (the header pill). */
export function needsAttention(health: PhoneHealth): boolean {
  return health.tone === "warning" || health.tone === "danger";
}
