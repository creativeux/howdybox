import { useEffect, useState } from "react";

/** Waiting this long is worth a word about it. */
export const SLOW_AFTER_MS = 15_000;

/** True once the component has been on screen for `ms`. */
export function useSlow(ms = SLOW_AFTER_MS) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), ms);
    return () => clearTimeout(timer);
  }, [ms]);
  return slow;
}
