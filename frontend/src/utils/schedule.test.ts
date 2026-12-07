import { describe, expect, it } from "vitest";
import {
  clockIn,
  formatClock,
  parseTime,
  ringSentence,
  ringStatus,
  toTimeString,
  todayHours,
  type ScheduleWindow,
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
    });
  });

  it("uses the weekend's start on a Friday night", () => {
    expect(ringStatus(HOURS, TZ, denver(6, "21:30"))).toEqual({
      kind: "quiet",
      until: 480,
    });
  });

  it("does not ring on a day type with no schedule, and finds the next one", () => {
    const weekdaysOnly = [HOURS[0]];
    expect(ringStatus(weekdaysOnly, TZ, denver(7, "12:00"))).toEqual({
      kind: "quiet",
      until: 420,
    });
  });

  it("supports a window that runs across midnight", () => {
    const overnight: ScheduleWindow[] = [
      { schedule_type: "weekday", active_start: "20:00", active_end: "07:00" },
    ];
    expect(ringStatus(overnight, TZ, denver(4, "23:00"))).toEqual({
      kind: "ringing",
      until: 420,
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
