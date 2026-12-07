/**
 * When a phone rings, worked out from its schedules in the phone's own
 * timezone. Mirrors the backend's `_is_in_active_window`
 * (backend/app/services/diagnostics.py): no schedules means it always rings,
 * a day type with no schedule does not ring that day, and a window whose
 * end is at or before its start runs overnight, into the next morning, and
 * belongs to the day it started on: a weekday window that starts on Friday
 * evening runs into Saturday morning, and Monday morning is the end of
 * Sunday night (the weekend's hours). The server pushes the hours to the
 * carrier the same way (`_tc_ranges` in
 * backend/app/services/parental_controls.py).
 */

export interface ScheduleWindow {
  schedule_type: "weekday" | "weekend";
  /** "HH:MM" or "HH:MM:SS", local to the phone's timezone. */
  active_start: string;
  active_end: string;
}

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

/** Day names by index, Sunday first, as `Date.getDay()` counts them. */
const SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const DAY_NAMES = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

const isWeekendDay = (weekday: number) => weekday === 0 || weekday === 6;

/**
 * The wall clock in a timezone: minutes after midnight and the day of the
 * week (0 is Sunday).
 */
export function clockIn(
  timezone: string | undefined,
  now: Date,
): { minutes: number; isWeekend: boolean; weekday: number } {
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
  const weekday = Math.max(0, SHORT_DAYS.indexOf(part("weekday") ?? ""));
  return {
    minutes: Number(part("hour")) * 60 + Number(part("minute")),
    isWeekend: isWeekendDay(weekday),
    weekday,
  };
}

/** Whether hours run overnight: they end at or before they start. */
export function isOvernight(start: number, end: number): boolean {
  return end <= start;
}

/**
 * When hours end, read as a time on their own: "8:00 PM" the same day,
 * "midnight", "7:00 AM the next morning" or "6:00 PM the next day".
 */
export function formatRingEnd(start: number, end: number): string {
  if (!isOvernight(start, end)) return formatClock(end);
  if (end === 0) return "midnight";
  return `${formatClock(end)} ${end < 12 * 60 ? "the next morning" : "the next day"}`;
}

/**
 * Hours in words: "7:00 AM to 8:00 PM", "7:00 PM to 7:00 AM the next
 * morning", "7:00 PM to midnight".
 */
export function formatRingHours(start: number, end: number): string {
  return `${formatClock(start)} to ${formatRingEnd(start, end)}`;
}

interface Hours {
  start: number;
  end: number;
}

function windowsFor(
  schedules: readonly ScheduleWindow[],
  isWeekend: boolean,
): Hours[] {
  const type = isWeekend ? "weekend" : "weekday";
  return schedules
    .filter((s) => s.schedule_type === type)
    .map((s) => ({
      start: parseTime(s.active_start),
      end: parseTime(s.active_end),
    }));
}

/**
 * The backend's rule for one moment (`weekday` 0 is Sunday): today's hours,
 * or the morning end of last night's, when last night's hours ran overnight.
 * The night belongs to the day it started on.
 */
function isActive(
  schedules: readonly ScheduleWindow[],
  weekday: number,
  minutes: number,
): boolean {
  const today = windowsFor(schedules, isWeekendDay(weekday));
  const yesterday = windowsFor(schedules, isWeekendDay((weekday + 6) % 7));
  return (
    today.some((w) =>
      isOvernight(w.start, w.end)
        ? minutes >= w.start
        : w.start <= minutes && minutes < w.end,
    ) || yesterday.some((w) => isOvernight(w.start, w.end) && minutes < w.end)
  );
}

/** The moments in a day at which the rule's answer can change. */
function changesOn(
  schedules: readonly ScheduleWindow[],
  weekday: number,
): number[] {
  const today = windowsFor(schedules, isWeekendDay(weekday));
  const yesterday = windowsFor(schedules, isWeekendDay((weekday + 6) % 7));
  return [
    0,
    ...today.flatMap((w) => [w.start, w.end]),
    ...yesterday.map((w) => w.end),
  ];
}

/** A day other than today, counted in calendar days in the phone's zone. */
export interface RingDay {
  /** Calendar days from today: 1 is tomorrow. */
  ahead: number;
  /** "Monday". */
  name: string;
}

export type RingStatus =
  /** No schedule: the phone rings at any hour. */
  | { kind: "always" }
  /**
   * Inside the set hours. `until` is the wall-clock time they next stop, in
   * minutes after midnight, on `day` (today when `day` is absent).
   */
  | { kind: "ringing"; until: number | null; day?: RingDay }
  /** Outside the set hours; `until` is when they next start (if ever). */
  | { kind: "quiet"; until: number | null; day?: RingDay }
  /** The hours could not be loaded, so nothing can be said. */
  | { kind: "unknown" };

/** How many calendar days ahead to look for the next change. */
const LOOK_AHEAD_DAYS = 8;

export function ringStatus(
  schedules: readonly ScheduleWindow[],
  timezone: string | undefined,
  now: Date = new Date(),
): RingStatus {
  if (schedules.length === 0) return { kind: "always" };
  const { minutes, weekday } = clockIn(timezone, now);
  const active = isActive(schedules, weekday, minutes);
  const kind = active ? "ringing" : "quiet";

  // Walk forward a calendar day at a time (never by 24 hours, which a
  // daylight-saving change makes a different day). Within a day the answer
  // can only change at midnight, at a start or end of that day's hours, or
  // at the morning end of the night before.
  for (let ahead = 0; ahead <= LOOK_AHEAD_DAYS; ahead++) {
    const day = (weekday + ahead) % 7;
    const moments = changesOn(schedules, day)
      .filter((m) => ahead > 0 || m > minutes)
      .sort((a, b) => a - b);
    for (const moment of moments) {
      if (isActive(schedules, day, moment) === active) continue;
      return ahead === 0
        ? { kind, until: moment }
        : { kind, until: moment, day: { ahead, name: DAY_NAMES[day] } };
    }
  }
  return { kind, until: null };
}

/**
 * When the hours next change, for the end of a sentence: "8:00 PM" today,
 * "midnight", "tomorrow 7:00 AM", "Monday 7:00 AM". `null` when they never do.
 */
export function ringUntil(status: RingStatus): string | null {
  if (status.kind === "always" || status.kind === "unknown") return null;
  if (status.until === null) return null;
  const clock = formatClock(status.until);
  if (!status.day) return clock;
  if (status.day.ahead === 1) {
    return status.until === 0 ? "midnight" : `tomorrow ${clock}`;
  }
  return `${status.day.name} ${clock}`;
}

/** The ring line under the phone's number: "Ringing until 8:00 PM". */
export function ringSentence(status: RingStatus): string {
  const until = ringUntil(status);
  switch (status.kind) {
    case "always":
      return "Rings at any hour";
    case "unknown":
      return "We couldn't check the hours just now";
    case "ringing":
      return until === null ? "Ringing" : `Ringing until ${until}`;
    case "quiet":
      return until === null ? "Quiet" : `Quiet until ${until}`;
  }
}

/**
 * Today's hours for the rules summary: "Today, 7:00 AM to 8:00 PM", or
 * "Today, 7:00 PM to 7:00 AM the next morning" for hours that run overnight.
 */
export function todayHours(
  schedules: readonly ScheduleWindow[],
  timezone: string | undefined,
  now: Date = new Date(),
): string {
  if (schedules.length === 0) return "At any hour";
  const [today] = windowsFor(schedules, clockIn(timezone, now).isWeekend);
  if (!today) return "Not today";
  return `Today, ${formatRingHours(today.start, today.end)}`;
}
