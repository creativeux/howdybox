import type { CallRecord } from "../hooks/useCallLog";

/** How long after setup a first call is still worth marking. */
const FRESH_DAYS = 14;

/**
 * The first answered incoming call since the phone was set up, if setup was
 * recent. Older phones return nothing: on a new browser there is no telling
 * whether the moment was already marked.
 */
export function firstRing(
  calls: readonly CallRecord[] | undefined,
  activatedAt: string | null | undefined,
  now: Date = new Date(),
): CallRecord | null {
  if (!calls || !activatedAt) return null;
  const since = new Date(activatedAt).getTime();
  if (Number.isNaN(since)) return null;
  if (now.getTime() - since > FRESH_DAYS * 86_400_000) return null;
  const answered = calls
    .filter(
      (call) =>
        call.direction === "incoming" &&
        call.disposition === "answered" &&
        new Date(call.date).getTime() >= since,
    )
    .sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  return answered[0] ?? null;
}
