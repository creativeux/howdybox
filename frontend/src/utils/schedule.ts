/**
 * When a phone rings, worked out from its schedules in the phone's own
 * timezone. Mirrors the backend's `_is_in_active_window`
 * (backend/app/services/diagnostics.py): no schedules means it always rings,
 * a day type with no schedule does not ring that day, and a window whose
 * start is after its end runs across midnight.
 */

export interface ScheduleWindow {
  schedule_type: "weekday" | "weekend";
  /** "HH:MM" or "HH:MM:SS", local to the phone's timezone. */
  active_start: string;
  active_end: string;
}

const DAY = 24 * 60;

/** Minutes after midnight from "HH:MM" or "HH:MM:SS". */
export function parseTime(time: string): number {
  const [hours, minutes] = time.split(":").map(Number);
  return hours * 60 + minutes;
}

/** "HH:MM" from minutes after midnight. */
export function toTimeString(minutes: number): string {
  const h = String(Math.floor(minutes / 60)).padStart(2, "0");
  const m = String(minutes % 60).padStart(2, "0");
  return `${h}:${m}`;
}

/** "7:00 AM" from minutes after midnight. */
export function formatClock(minutes: number): string {
  const hour24 = Math.floor(minutes / 60) % 24;
  const minute = minutes % 60;
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12;
  return `${hour12}:${String(minute).padStart(2, "0")} ${hour24 < 12 ? "AM" : "PM"}`;
}

/** The wall clock in a timezone: minutes after midnight and the day type. */
export function clockIn(
  timezone: string | undefined,
  now: Date,
): { minutes: number; isWeekend: boolean } {
  const read = (timeZone: string | undefined) =>
    new Intl.DateTimeFormat("en-US", {
      timeZone,
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(now);
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = read(timezone);
  } catch {
    // An unknown zone name: fall back to the browser's own clock.
    parts = read(undefined);
  }
  const part = (type: string) => parts.find((p) => p.type === type)?.value;
  const weekday = part("weekday");
  return {
    minutes: Number(part("hour")) * 60 + Number(part("minute")),
    isWeekend: weekday === "Sat" || weekday === "Sun",
  };
}

function windowFor(schedules: readonly ScheduleWindow[], isWeekend: boolean) {
  const found = schedules.find(
    (s) => s.schedule_type === (isWeekend ? "weekend" : "weekday"),
  );
  return found
    ? { start: parseTime(found.active_start), end: parseTime(found.active_end) }
    : null;
}

export type RingStatus =
  /** No schedule: the phone rings at any hour. */
  | { kind: "always" }
  /** Inside the set hours; `until` is when they end today. */
  | { kind: "ringing"; until: number }
  /** Outside the set hours; `until` is when they next start (if ever). */
  | { kind: "quiet"; until: number | null };

export function ringStatus(
  schedules: readonly ScheduleWindow[],
  timezone: string | undefined,
  now: Date = new Date(),
): RingStatus {
  if (schedules.length === 0) return { kind: "always" };
  const { minutes, isWeekend } = clockIn(timezone, now);
  const today = windowFor(schedules, isWeekend);

  if (today) {
    const overnight = today.start > today.end;
    const active = overnight
      ? minutes >= today.start || minutes < today.end
      : minutes >= today.start && minutes < today.end;
    if (active) return { kind: "ringing", until: today.end };
    // Before today's start (for an overnight window: between end and start).
    if (minutes < today.start) return { kind: "quiet", until: today.start };
  }

  // Past today's hours: the next day that has a schedule decides.
  for (let ahead = 1; ahead <= 7; ahead++) {
    const later = new Date(now.getTime() + ahead * DAY * 60_000);
    const next = windowFor(schedules, clockIn(timezone, later).isWeekend);
    if (next) return { kind: "quiet", until: next.start };
  }
  return { kind: "quiet", until: null };
}

/** The ring line under the phone's number: "Ringing until 8:00 PM". */
export function ringSentence(status: RingStatus): string {
  switch (status.kind) {
    case "always":
      return "Rings at any hour";
    case "ringing":
      return `Ringing until ${formatClock(status.until)}`;
    case "quiet":
      return status.until === null
        ? "Quiet"
        : `Quiet until ${formatClock(status.until)}`;
  }
}

/** Today's hours for the rules summary: "Today, 7:00 AM to 8:00 PM". */
export function todayHours(
  schedules: readonly ScheduleWindow[],
  timezone: string | undefined,
  now: Date = new Date(),
): string {
  if (schedules.length === 0) return "At any hour";
  const today = windowFor(schedules, clockIn(timezone, now).isWeekend);
  if (!today) return "Not today";
  return `Today, ${formatClock(today.start)} to ${formatClock(today.end)}`;
}
