import { useState } from "react";
import { firstRing } from "../utils/firstRing";
import { useCallLog } from "./useCallLog";

const key = (did: string) => `howdybox:first-ring:${did}`;

function wasMarked(did: string): boolean {
  try {
    return window.localStorage.getItem(key(did)) !== null;
  } catch {
    // Storage is unavailable (private mode): don't show what can't be put away.
    return true;
  }
}

/**
 * The phone's first answered call, to be marked once. `dismiss` puts it away
 * for good on this browser.
 */
export function useFirstRing(
  did: string,
  activatedAt: string | null | undefined,
) {
  const [marked, setMarked] = useState(() => wasMarked(did));
  const eligible = !marked && !!activatedAt;
  const { data } = useCallLog({ did }, eligible);
  const call = eligible ? firstRing(data?.calls, activatedAt) : null;

  const dismiss = () => {
    try {
      window.localStorage.setItem(key(did), new Date().toISOString());
    } catch {
      // Nothing to do: it is hidden for this visit either way.
    }
    setMarked(true);
  };

  return { call, dismiss };
}
