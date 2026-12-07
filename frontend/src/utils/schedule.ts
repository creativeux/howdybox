/**
 * When a phone rings, worked out from its schedules in the phone's own
 * timezone. Mirrors the backend's `_is_in_active_window`
 * (backend/app/services/diagnostics.py): no schedules means it always rings,
 * a day type with no schedule does not ring that day, and a window whose
 * start is after its end runs across midnight, but only within days of its
 * own type: a weekday overnight window stops at Saturday 00:00, and a weekend
 * one is already active from Saturday 00:00 until its end.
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

/** The clock the phone's carrier applies ring hours on (US Eastern). */
const CARRIER_ZONE = "America/New_York";
const DAY_MINUTES = 24 * 60;

/**
 * How far the carrier's clock is ahead of a timezone's, in minutes between
 * -12 and +12 hours: positive west of US Eastern, negative east of it.
 */
function carrierAhead(timezone: string | undefined, now: Date): number {
  const local = clockIn(timezone, now).minutes;
  const carrier = clockIn(CARRIER_ZONE, now).minutes;
  return (
    ((((carrier - local) % DAY_MINUTES) + DAY_MINUTES + DAY_MINUTES / 2) %
      DAY_MINUTES) -
    DAY_MINUTES / 2
  );
}

/**
 * The latest time ring hours can end in a timezone and still be saved, in
 * minutes after midnight. The server turns down hours that reach midnight on
 * the carrier's clock (`_tc_hours` in backend/app/services/
 * parental_controls.py), so west of US Eastern the day ends early: 8:45 PM
 * Pacific, for one. This is only that one bound, for choosing starting hours
 * the server will accept; the server remains the judge of any hours.
 */
export function latestRingEnd(
  timezone: string | undefined,
  now: Date = new Date(),
  step = 15,
): number {
  return DAY_MINUTES - step - Math.max(0, carrierAhead(timezone, now));
}

/**
 * The mirror of `latestRingEnd`: the earliest time ring hours can start in a
 * timezone and still be saved, in minutes after midnight. East of US Eastern
 * the carrier's day starts late (1:00 AM in Halifax, 1:30 AM in St. John's):
 * hours that start before then begin on the carrier's day before, which the
 * server turns down the same way.
 */
export function earliestRingStart(
  timezone: string | undefined,
  now: Date = new Date(),
  step = 15,
): number {
  const behind = Math.max(0, -carrierAhead(timezone, now));
  return Math.ceil(behind / step) * step;
}

/** Ring hours for one kind of day, in minutes after midnight. */
export interface RingHours {
  start: number;
  end: number;
}

/**
 * Moves ring hours to fit what the server is known to accept in a timezone:
 * starting no earlier and ending no later than the carrier's day allows.
 * Used for the hours offered when none are saved, never for saved ones.
 */
export function fitRingHours(
  hours: RingHours,
  timezone: string | undefined,
  now: Date = new Date(),
  step = 15,
): RingHours {
  const earliest = earliestRingStart(timezone, now, step);
  const latest = latestRingEnd(timezone, now, step);
  const start = Math.max(hours.start, earliest);
  const end = Math.min(Math.max(hours.end, start + step), latest);
  return { start: Math.min(start, end - step), end };
}

export type RingHoursFault = "starts_too_early" | "ends_too_late";

/**
 * Which side of these hours the server is known to turn down in a timezone,
 * if either. Only one side can be at fault in any one timezone: the end west
 * of US Eastern, the start east of it.
 */
export function ringHoursFault(
  hours: RingHours,
  timezone: string | undefined,
  now: Date = new Date(),
  step = 15,
): RingHoursFault | null {
  if (hours.start < earliestRingStart(timezone, now, step)) {
    return "starts_too_early";
  }
  if (hours.end > latestRingEnd(timezone, now, step)) return "ends_too_late";
  return null;
}

/**
 * The side that can be at fault in a timezone at all, for when the server
 * turns hours down that look fine from here.
 */
export function ringHoursFaultSide(
  timezone: string | undefined,
  now: Date = new Date(),
): RingHoursFault {
  return carrierAhead(timezone, now) < 0 ? "starts_too_early" : "ends_too_late";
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

/** The backend's rule for one moment, given that day type's windows. */
function isActive(windows: readonly Hours[], minutes: number): boolean {
  return windows.some((w) =>
    w.start <= w.end
      ? w.start <= minutes && minutes < w.end
      : minutes >= w.start || minutes < w.end,
  );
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
  const active = isActive(
    windowsFor(schedules, isWeekendDay(weekday)),
    minutes,
  );
  const kind = active ? "ringing" : "quiet";

  // Walk forward a calendar day at a time (never by 24 hours, which a
  // daylight-saving change makes a different day). Within a day the answer
  // can only change at midnight or at a window's start or end.
  for (let ahead = 0; ahead <= LOOK_AHEAD_DAYS; ahead++) {
    const day = (weekday + ahead) % 7;
    const windows = windowsFor(schedules, isWeekendDay(day));
    const moments = [0, ...windows.flatMap((w) => [w.start, w.end])]
      .filter((m) => ahead > 0 || m > minutes)
      .sort((a, b) => a - b);
    for (const moment of moments) {
      if (isActive(windows, moment) === active) continue;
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

/** Today's hours for the rules summary: "Today, 7:00 AM to 8:00 PM". */
export function todayHours(
  schedules: readonly ScheduleWindow[],
  timezone: string | undefined,
  now: Date = new Date(),
): string {
  if (schedules.length === 0) return "At any hour";
  const [today] = windowsFor(schedules, clockIn(timezone, now).isWeekend);
  if (!today) return "Not today";
  return `Today, ${formatClock(today.start)} to ${formatClock(today.end)}`;
}
