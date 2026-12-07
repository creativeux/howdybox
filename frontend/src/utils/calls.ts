import type { CallRecord } from "../hooks/useCallLog";

function parseCallerName(callerId: string): string | null {
  const match = callerId.match(/^"([^"]+)"/);
  return match ? match[1] : null;
}

export function callerDisplay(call: CallRecord): string | null {
  // A matched saved contact applies to any direction (e.g. an outgoing call to
  // Grandma). The caller-id CNAM fallback is only meaningful for incoming calls.
  if (call.contact_name) return call.contact_name;
  if (call.direction !== "incoming") return null;
  return parseCallerName(call.caller_id);
}

/** "Incoming · missed": which way the call went and how it ended. */
export function callOutcome(call: CallRecord): string {
  const incoming = call.direction === "incoming";
  const outcome = {
    answered: "answered",
    missed: incoming ? "missed" : "no answer",
    busy: "busy",
    failed: "didn't connect",
  }[call.disposition];
  if (incoming && call.disposition !== "answered") {
    // Say why nobody was reached when the carrier's record tells us.
    const where = call.sent_to_voicemail ? ", sent to voicemail" : "";
    if (call.reason === "phone_unreachable") {
      return `Incoming · couldn't reach the phone${where}`;
    }
    if (call.reason === "not_on_list") {
      return `Incoming · not on the list${where}`;
    }
    if (call.reason === "after_hours") {
      return `Incoming · after hours${where}`;
    }
    if (call.sent_to_voicemail) return "Incoming · sent to voicemail";
  }
  return `${incoming ? "Incoming" : "Outgoing"} · ${outcome}`;
}

/** "18 min", "45 sec", "1 hr 5 min"; a dash for a call that never connected. */
export function callDuration(seconds: number): string {
  if (seconds <= 0) return "—";
  if (seconds < 60) return `${seconds} sec`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return rest
    ? `${Math.floor(minutes / 60)} hr ${rest} min`
    : `${minutes / 60} hr`;
}

function formatIn(
  date: Date,
  timezone: string | undefined,
  options: Intl.DateTimeFormatOptions,
): string {
  try {
    return new Intl.DateTimeFormat("en-US", {
      ...options,
      timeZone: timezone,
    }).format(date);
  } catch {
    // An unknown zone name: fall back to the browser's own clock.
    return new Intl.DateTimeFormat("en-US", options).format(date);
  }
}

/** The calendar day of an instant in a timezone, as "YYYY-MM-DD". */
export function dayKey(date: Date, timezone: string | undefined): string {
  // en-CA formats dates as YYYY-MM-DD.
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(
      date,
    );
  } catch {
    return new Intl.DateTimeFormat("en-CA").format(date);
  }
}

/** "4:12 PM" in the phone's timezone. */
export function callTime(
  dateStr: string,
  timezone: string | undefined,
): string {
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) return dateStr;
  return formatIn(date, timezone, { hour: "numeric", minute: "2-digit" });
}

/** "Today", "Yesterday" or "Monday, Dec 1" in the phone's timezone. */
export function callDay(
  dateStr: string,
  timezone: string | undefined,
  now: Date = new Date(),
): string {
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) return dateStr;
  const key = dayKey(date, timezone);
  if (key === dayKey(now, timezone)) return "Today";
  if (key === dayKey(new Date(now.getTime() - 86_400_000), timezone)) {
    return "Yesterday";
  }
  return formatIn(date, timezone, {
    weekday: "long",
    month: "short",
    day: "numeric",
  });
}

/** For a mixed list: the time for today's calls, otherwise the day. */
export function callWhen(
  dateStr: string,
  timezone: string | undefined,
  now: Date = new Date(),
): string {
  const day = callDay(dateStr, timezone, now);
  return day === "Today" ? callTime(dateStr, timezone) : day;
}

/** For a sentence: "at 4:12 PM today", "yesterday", "on Monday, Mar 2". */
export function callWhenPhrase(
  dateStr: string,
  timezone: string | undefined,
  now: Date = new Date(),
): string {
  const day = callDay(dateStr, timezone, now);
  if (day === "Today") return `at ${callTime(dateStr, timezone)} today`;
  if (day === "Yesterday") return "yesterday";
  return `on ${day}`;
}

/** Calls grouped by calendar day, keeping their order. */
export function groupCallsByDay(
  calls: readonly CallRecord[],
  timezone: string | undefined,
  now: Date = new Date(),
): { day: string; calls: CallRecord[] }[] {
  const groups: { day: string; calls: CallRecord[] }[] = [];
  for (const call of calls) {
    const day = callDay(call.date, timezone, now);
    const last = groups[groups.length - 1];
    if (last && last.day === day) last.calls.push(call);
    else groups.push({ day, calls: [call] });
  }
  return groups;
}
