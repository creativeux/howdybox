import { useState } from "react";
import { firstRing, isFreshSetup } from "../utils/firstRing";
import { useCallLog } from "./useCallLog";

const key = (did: string) => `howdybox:first-ring:${did}`;

/** The calendar day (UTC) of an ISO time, as the call log takes it. */
const day = (iso: string | null | undefined) => iso?.slice(0, 10) || undefined;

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
  // Only a recent setup is asked about, so the range below is never more
  // than the freshness window. An older phone on a browser that never put
  // the card away would otherwise fetch its whole history on every visit,
  // and past the carrier's limit on a range, fail each time.
  const eligible = !marked && isFreshSetup(activatedAt);
  // Ask for everything since setup. The default range is the last week, and
  // on day ten that would crown a later call as the first.
  const { data } = useCallLog(
    { did, dateFrom: day(activatedAt), dateTo: day(new Date().toISOString()) },
    eligible,
  );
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
