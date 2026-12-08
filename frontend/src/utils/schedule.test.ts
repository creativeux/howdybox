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
  formatRingHours,
  formatRingEnd,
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

  it("runs a Friday-night weekday window into Saturday morning, as the server does", () => {
    const overnight: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "20:00", active_end: "07:00" },
    ];
    const friday = ringStatus(overnight, TZ, denver(6, "23:00"));
    expect(friday).toEqual({
      kind: "ringing",
      until: 420,
      day: { ahead: 1, name: "Saturday" },
    });
    expect(ringSentence(friday)).toBe("Ringing until tomorrow 7:00 AM");
    expect(ringSentence(ringStatus(overnight, TZ, denver(7, "03:00")))).toBe(
      "Ringing until 7:00 AM",
    );
    // After that the weekend is quiet, until Monday evening: Monday's small
    // hours are the end of Sunday night, which has no weekday hours.
    expect(ringSentence(ringStatus(overnight, TZ, denver(7, "08:00")))).toBe(
      "Quiet until Monday 8:00 PM",
    );
    expect(ringSentence(ringStatus(overnight, TZ, denver(1, "22:00")))).toBe(
      "Quiet until tomorrow 8:00 PM",
    );
  });

  it("runs a Sunday-night weekend window into Monday morning, as the server does", () => {
    const weekend: ScheduleWindow[] = [
      { schedule_type: "weekend", active_start: "22:00", active_end: "06:00" },
    ];
    // Friday night is a weekday night: quiet until Saturday 10 PM.
    expect(ringSentence(ringStatus(weekend, TZ, denver(6, "23:00")))).toBe(
      "Quiet until tomorrow 10:00 PM",
    );
    expect(ringSentence(ringStatus(weekend, TZ, denver(7, "01:00")))).toBe(
      "Quiet until 10:00 PM",
    );
    // Sunday 11 PM: the window runs on to 6 AM Monday.
    expect(ringSentence(ringStatus(weekend, TZ, denver(1, "23:00")))).toBe(
      "Ringing until tomorrow 6:00 AM",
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
    // The rule of `_is_in_active_window`, written out again here: a night
    // belongs to the day it started on.
    const serverSays = (
      schedules: ScheduleWindow[],
      weekday: number,
      minutes: number,
    ) => {
      const covers = (s: ScheduleWindow, day: number) =>
        (s.schedule_type === "weekend") === (day === 0 || day === 6);
      const yesterday = (weekday + 6) % 7;
      return schedules.some((s) => {
        const start = parseTime(s.active_start);
        const end = parseTime(s.active_end);
        if (start < end) {
          return covers(s, weekday) && start <= minutes && minutes < end;
        }
        return (
          (covers(s, weekday) && minutes >= start) ||
          (covers(s, yesterday) && minutes < end)
        );
      });
    };
    const mixed: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "20:00", active_end: "07:00" },
      { schedule_type: "weekend", active_start: "22:30", active_end: "09:15" },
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
    const overnight: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "19:00", active_end: "07:00" },
    ];
    expect(todayHours(overnight, TZ, denver(4, "10:00"))).toBe(
      "Today, 7:00 PM to 7:00 AM the next morning",
    );
  });

  it("words hours that run overnight", () => {
    expect(formatRingHours(7 * 60, 20 * 60)).toBe("7:00 AM to 8:00 PM");
    expect(formatRingHours(19 * 60, 7 * 60)).toBe(
      "7:00 PM to 7:00 AM the next morning",
    );
    expect(formatRingHours(19 * 60, 0)).toBe("7:00 PM to midnight");
    expect(formatRingHours(19 * 60, 18 * 60)).toBe(
      "7:00 PM to 6:00 PM the next day",
    );
    expect(formatRingEnd(7 * 60, 20 * 60)).toBe("8:00 PM");
  });
});
