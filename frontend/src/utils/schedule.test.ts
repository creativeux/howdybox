import { describe, expect, it } from "vitest";
import {
  clockIn,
  formatClock,
  parseTime,
  ringSentence,
  ringStatus,
  ringUntil,
  toTimeString,
  todayHours,
  type ScheduleWindow,
  latestRingEnd,
  earliestRingStart,
  fitRingHours,
  ringHoursFault,
  ringHoursFaultSide,
} from "./schedule";

const TZ = "America/Denver";
const HOURS: ScheduleWindow[] = [
  { schedule_type: "weekday", active_start: "07:00:00", active_end: "20:00" },
  { schedule_type: "weekend", active_start: "08:00", active_end: "21:00" },
];

/** A Denver wall-clock time in March 2026 (UTC-7 before the 8th). */
const denver = (day: number, time: string) =>
  new Date(`2026-03-0${day}T${time}:00-07:00`);
// 2026-03-04 is a Wednesday, 03-06 a Friday, 03-07 a Saturday, 03-01 a Sunday.

describe("time helpers", () => {
  it("parses and formats", () => {
    expect(parseTime("07:30:00")).toBe(450);
    expect(parseTime("20:00")).toBe(1200);
    expect(toTimeString(450)).toBe("07:30");
    expect(formatClock(0)).toBe("12:00 AM");
    expect(formatClock(12 * 60 + 15)).toBe("12:15 PM");
    expect(formatClock(23 * 60 + 45)).toBe("11:45 PM");
  });

  it("reads the clock in the phone's timezone, not the browser's", () => {
    // 03:30 UTC on Saturday is 8:30 PM Friday in Denver.
    const now = new Date("2026-03-07T03:30:00Z");
    expect(clockIn(TZ, now)).toEqual({
      minutes: 20 * 60 + 30,
      isWeekend: false,
      weekday: 5,
    });
  });

  it("falls back to the browser's clock for an unknown timezone", () => {
    expect(() => clockIn("Not/AZone", new Date())).not.toThrow();
  });
});

describe("ringStatus", () => {
  it("always rings with no schedule", () => {
    expect(ringStatus([], TZ, denver(4, "03:00"))).toEqual({ kind: "always" });
  });

  it("rings inside today's hours, until they end", () => {
    expect(ringStatus(HOURS, TZ, denver(4, "16:12"))).toEqual({
      kind: "ringing",
      until: 1200,
    });
  });

  it("treats the end of the window as outside it", () => {
    expect(ringStatus(HOURS, TZ, denver(4, "20:00")).kind).toBe("quiet");
    expect(ringStatus(HOURS, TZ, denver(4, "07:00")).kind).toBe("ringing");
  });

  it("is quiet before today's hours, until they start", () => {
    expect(ringStatus(HOURS, TZ, denver(4, "06:10"))).toEqual({
      kind: "quiet",
      until: 420,
    });
  });

  it("is quiet after today's hours, until tomorrow's start", () => {
    expect(ringStatus(HOURS, TZ, denver(4, "21:30"))).toEqual({
      kind: "quiet",
      until: 420,
      day: { ahead: 1, name: "Thursday" },
    });
  });

  it("uses the weekend's start on a Friday night", () => {
    expect(ringStatus(HOURS, TZ, denver(6, "21:30"))).toEqual({
      kind: "quiet",
      until: 480,
      day: { ahead: 1, name: "Saturday" },
    });
  });

  it("does not ring on a day type with no schedule, and finds the next one", () => {
    const weekdaysOnly = [HOURS[0]];
    // Saturday noon: quiet until Monday, not "7:00 AM" with no day.
    const saturday = ringStatus(weekdaysOnly, TZ, denver(7, "12:00"));
    expect(saturday).toEqual({
      kind: "quiet",
      until: 420,
      day: { ahead: 2, name: "Monday" },
    });
    expect(ringSentence(saturday)).toBe("Quiet until Monday 7:00 AM");
    // Friday 9 PM, after the weekday hours: the same Monday.
    expect(ringSentence(ringStatus(weekdaysOnly, TZ, denver(6, "21:00")))).toBe(
      "Quiet until Monday 7:00 AM",
    );
  });

  it("stops a weekday overnight window at Saturday midnight, as the server does", () => {
    const overnight: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "20:00", active_end: "07:00" },
    ];
    const friday = ringStatus(overnight, TZ, denver(6, "23:00"));
    expect(friday).toEqual({
      kind: "ringing",
      until: 0,
      day: { ahead: 1, name: "Saturday" },
    });
    expect(ringSentence(friday)).toBe("Ringing until midnight");
    // All weekend it is quiet, and Monday begins inside the window.
    expect(ringSentence(ringStatus(overnight, TZ, denver(7, "03:00")))).toBe(
      "Quiet until Monday 12:00 AM",
    );
    expect(ringSentence(ringStatus(overnight, TZ, denver(1, "22:00")))).toBe(
      "Quiet until midnight",
    );
  });

  it("starts a weekend overnight window at Saturday midnight, as the server does", () => {
    const weekend: ScheduleWindow[] = [
      { schedule_type: "weekend", active_start: "22:00", active_end: "06:00" },
    ];
    expect(ringSentence(ringStatus(weekend, TZ, denver(6, "21:00")))).toBe(
      "Quiet until midnight",
    );
    expect(ringSentence(ringStatus(weekend, TZ, denver(7, "01:00")))).toBe(
      "Ringing until 6:00 AM",
    );
    // Sunday 11 PM: the window ends with the weekend, not at 6 AM Monday.
    expect(ringSentence(ringStatus(weekend, TZ, denver(1, "23:00")))).toBe(
      "Ringing until midnight",
    );
  });

  it("steps by calendar day across the spring-forward change", () => {
    // 2026-03-08 is 23 hours long in Denver. Saturday 11:30 PM plus 24 hours
    // is Monday 12:30 AM, which would skip Sunday altogether.
    const weekendOnly: ScheduleWindow[] = [
      { schedule_type: "weekend", active_start: "08:00", active_end: "21:00" },
    ];
    const saturdayNight = new Date("2026-03-07T23:30:00-07:00");
    expect(ringStatus(weekendOnly, TZ, saturdayNight)).toEqual({
      kind: "quiet",
      until: 480,
      day: { ahead: 1, name: "Sunday" },
    });
    // Sunday 9:30 PM (now UTC-6): next weekend, six calendar days on.
    const sundayNight = new Date("2026-03-08T21:30:00-06:00");
    expect(ringSentence(ringStatus(weekendOnly, TZ, sundayNight))).toBe(
      "Quiet until Saturday 8:00 AM",
    );
  });

  it("agrees with the server's rule at every quarter hour of a week", () => {
    // The rule of `_is_in_active_window`, written out again here.
    const serverSays = (
      schedules: ScheduleWindow[],
      weekday: number,
      minutes: number,
    ) =>
      schedules.some((s) => {
        const weekendDay = weekday === 0 || weekday === 6;
        if ((s.schedule_type === "weekend") !== weekendDay) return false;
        const start = parseTime(s.active_start);
        const end = parseTime(s.active_end);
        return start <= end
          ? start <= minutes && minutes < end
          : minutes >= start || minutes < end;
      });
    const mixed: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "20:00", active_end: "07:00" },
      { schedule_type: "weekend", active_start: "09:00", active_end: "18:30" },
    ];
    // 2026-03-01 is a Sunday; the week stays clear of the clock change.
    for (let step = 0; step < 7 * 96; step++) {
      const now = new Date(Date.UTC(2026, 2, 1, 7, step * 15));
      const { weekday, minutes } = clockIn(TZ, now);
      const status = ringStatus(mixed, TZ, now);
      expect(status.kind).toBe(
        serverSays(mixed, weekday, minutes) ? "ringing" : "quiet",
      );
      if (status.kind !== "ringing" && status.kind !== "quiet") continue;
      // The moment it names is the first one where the server's answer flips.
      const ahead = status.day?.ahead ?? 0;
      const changeDay = (weekday + ahead) % 7;
      const before = (status.until! + 7 * 1440 - 1) % 1440;
      const beforeDay = status.until === 0 ? (changeDay + 6) % 7 : changeDay;
      expect(serverSays(mixed, changeDay, status.until!)).toBe(
        status.kind === "quiet",
      );
      expect(serverSays(mixed, beforeDay, before)).toBe(
        status.kind === "ringing",
      );
    }
  });

  it("supports a window that runs across midnight", () => {
    const overnight: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "20:00", active_end: "07:00" },
    ];
    expect(ringStatus(overnight, TZ, denver(4, "23:00"))).toEqual({
      kind: "ringing",
      until: 420,
      day: { ahead: 1, name: "Thursday" },
    });
    expect(ringStatus(overnight, TZ, denver(4, "03:00")).kind).toBe("ringing");
    expect(ringStatus(overnight, TZ, denver(4, "12:00"))).toEqual({
      kind: "quiet",
      until: 1200,
    });
  });
});

describe("sentences", () => {
  it("words the ring line", () => {
    expect(ringSentence({ kind: "always" })).toBe("Rings at any hour");
    expect(ringSentence({ kind: "ringing", until: 1200 })).toBe(
      "Ringing until 8:00 PM",
    );
    expect(ringSentence({ kind: "quiet", until: 420 })).toBe(
      "Quiet until 7:00 AM",
    );
    expect(ringSentence({ kind: "quiet", until: null })).toBe("Quiet");
    expect(
      ringSentence({
        kind: "quiet",
        until: 420,
        day: { ahead: 1, name: "Thursday" },
      }),
    ).toBe("Quiet until tomorrow 7:00 AM");
    expect(
      ringSentence({
        kind: "quiet",
        until: 420,
        day: { ahead: 3, name: "Monday" },
      }),
    ).toBe("Quiet until Monday 7:00 AM");
    expect(ringSentence({ kind: "unknown" })).toBe(
      "We couldn't check the hours just now",
    );
    expect(ringUntil({ kind: "always" })).toBeNull();
  });

  it("words today's hours", () => {
    expect(todayHours(HOURS, TZ, denver(4, "10:00"))).toBe(
      "Today, 7:00 AM to 8:00 PM",
    );
    expect(todayHours(HOURS, TZ, denver(7, "10:00"))).toBe(
      "Today, 8:00 AM to 9:00 PM",
    );
    expect(todayHours([], TZ, denver(4, "10:00"))).toBe("At any hour");
    expect(todayHours([HOURS[0]], TZ, denver(7, "10:00"))).toBe("Not today");
  });
});

describe("latestRingEnd", () => {
  const winter = new Date("2026-01-15T18:00:00Z");
  const summer = new Date("2026-07-15T18:00:00Z");
  const clock = (minutes: number) =>
    `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;

  it.each([
    ["America/New_York", "23:45", "23:45"],
    ["America/Chicago", "22:45", "22:45"],
    ["America/Denver", "21:45", "21:45"],
    // Arizona keeps one clock all year, so it drifts against Eastern.
    ["America/Phoenix", "21:45", "20:45"],
    ["America/Los_Angeles", "20:45", "20:45"],
    ["America/Anchorage", "19:45", "19:45"],
    ["Pacific/Honolulu", "18:45", "17:45"],
  ])(
    "ends the day before midnight Eastern in %s",
    (zone, inWinter, inSummer) => {
      expect(clock(latestRingEnd(zone, winter))).toBe(inWinter);
      expect(clock(latestRingEnd(zone, summer))).toBe(inSummer);
    },
  );

  it("is the whole day east of Eastern", () => {
    expect(clock(latestRingEnd("America/Halifax", winter))).toBe("23:45");
    expect(clock(latestRingEnd("Europe/London", summer))).toBe("23:45");
  });
});

describe("earliestRingStart", () => {
  const winter = new Date("2026-01-15T18:00:00Z");
  const summer = new Date("2026-07-15T18:00:00Z");
  const clock = (minutes: number) =>
    `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;

  it.each([
    ["America/Halifax", "1:00", "1:00"],
    ["America/St_Johns", "1:30", "1:30"],
    ["Europe/London", "5:00", "5:00"],
  ])("starts the day at midnight Eastern in %s", (zone, inWinter, inSummer) => {
    expect(clock(earliestRingStart(zone, winter))).toBe(inWinter);
    expect(clock(earliestRingStart(zone, summer))).toBe(inSummer);
  });

  it.each([
    "America/New_York",
    "America/Chicago",
    "America/Phoenix",
    "America/Los_Angeles",
    "Pacific/Honolulu",
  ])("is midnight at or west of Eastern, in both seasons: %s", (zone) => {
    expect(earliestRingStart(zone, winter)).toBe(0);
    expect(earliestRingStart(zone, summer)).toBe(0);
  });
});

describe("ring hours the server accepts", () => {
  const winter = new Date("2026-01-15T18:00:00Z");
  const summer = new Date("2026-07-15T18:00:00Z");
  const h = (start: number, end: number) => ({
    start: start * 60,
    end: end * 60,
  });
  const WEEKEND = h(8, 21);

  it.each([
    ["America/Halifax", winter, null],
    ["America/St_Johns", summer, null],
    // 9 PM Pacific is midnight Eastern.
    ["America/Los_Angeles", winter, "ends_too_late"],
    ["America/Los_Angeles", summer, "ends_too_late"],
    ["Pacific/Honolulu", winter, "ends_too_late"],
    ["Pacific/Honolulu", summer, "ends_too_late"],
    // Arizona: two hours behind Eastern in winter, three in summer.
    ["America/Phoenix", winter, null],
    ["America/Phoenix", summer, "ends_too_late"],
  ] as const)("judges 8 AM to 9 PM in %s at %s", (zone, now, fault) => {
    expect(ringHoursFault(WEEKEND, zone, now)).toBe(fault);
  });

  it("finds a start before the carrier's day east of Eastern", () => {
    expect(ringHoursFault(h(0.5, 20), "America/Halifax", winter)).toBe(
      "starts_too_early",
    );
    expect(ringHoursFault(h(1, 20), "America/Halifax", winter)).toBeNull();
    expect(ringHoursFault(h(1, 20), "America/St_Johns", summer)).toBe(
      "starts_too_early",
    );
    expect(ringHoursFault(h(1.5, 20), "America/St_Johns", summer)).toBeNull();
    // The same start is fine where the day starts at midnight.
    expect(
      ringHoursFault(h(0.5, 20), "America/Los_Angeles", winter),
    ).toBeNull();
  });

  it("knows which side a timezone can fail on", () => {
    expect(ringHoursFaultSide("America/Halifax", winter)).toBe(
      "starts_too_early",
    );
    expect(ringHoursFaultSide("America/St_Johns", summer)).toBe(
      "starts_too_early",
    );
    expect(ringHoursFaultSide("America/Los_Angeles", summer)).toBe(
      "ends_too_late",
    );
    expect(ringHoursFaultSide("America/New_York", winter)).toBe(
      "ends_too_late",
    );
  });

  it.each([
    ["America/Halifax", winter, h(8, 21)],
    ["America/St_Johns", summer, h(8, 21)],
    ["America/Los_Angeles", winter, h(8, 20.75)],
    ["Pacific/Honolulu", winter, h(8, 18.75)],
    ["Pacific/Honolulu", summer, h(8, 17.75)],
    ["America/Phoenix", winter, h(8, 21)],
    ["America/Phoenix", summer, h(8, 20.75)],
    // Far east of Eastern the carrier's day starts after the default does.
    ["Europe/Moscow", winter, h(8, 21)],
    ["Asia/Kolkata", winter, h(10.5, 21)],
  ] as const)(
    "fits 8 AM to 9 PM into the day in %s at %s",
    (zone, now, fit) => {
      const fitted = fitRingHours(WEEKEND, zone, now);
      expect(fitted).toEqual(fit);
      expect(ringHoursFault(fitted, zone, now)).toBeNull();
    },
  );

  it("moves an early start later, keeping the hours in order", () => {
    expect(fitRingHours(h(0, 1), "America/St_Johns", winter)).toEqual({
      start: 90,
      end: 105,
    });
    expect(fitRingHours(h(22, 23), "Pacific/Honolulu", summer)).toEqual({
      start: 17 * 60 + 30,
      end: 17 * 60 + 45,
    });
  });
});
