import { describe, expect, it } from "vitest";
import type { CallRecord } from "../hooks/useCallLog";
import {
  callDay,
  callDuration,
  callOutcome,
  callTime,
  callWhen,
  callerDisplay,
  groupCallsByDay,
} from "./calls";

function makeCall(overrides: Partial<CallRecord> = {}): CallRecord {
  return {
    id: "1",
    date: "2026-03-04T14:00:00Z",
    direction: "incoming",
    phone_number: "5551234567",
    caller_id: "5551234567",
    contact_name: null,
    disposition: "answered",
    duration_seconds: 60,
    duration_display: "1m 0s",
    ...overrides,
  } as CallRecord;
}

describe("callerDisplay", () => {
  it("shows the matched contact name for an incoming call", () => {
    expect(callerDisplay(makeCall({ contact_name: "Grandma" }))).toBe(
      "Grandma",
    );
  });

  it("shows the matched contact name for an outgoing call too", () => {
    expect(
      callerDisplay(
        makeCall({ direction: "outgoing", contact_name: "Grandma" }),
      ),
    ).toBe("Grandma");
  });

  it("falls back to a quoted CNAM in the caller id for incoming calls", () => {
    expect(
      callerDisplay(makeCall({ caller_id: '"JANE DOE" 5551234567' })),
    ).toBe("JANE DOE");
  });

  it("returns null for an outgoing call with no matched contact", () => {
    expect(callerDisplay(makeCall({ direction: "outgoing" }))).toBeNull();
  });

  it("returns null for an incoming call with no name available", () => {
    expect(callerDisplay(makeCall({ caller_id: "5551234567" }))).toBeNull();
  });
});

describe("callOutcome", () => {
  it("words the direction and how the call ended", () => {
    expect(callOutcome(makeCall())).toBe("Incoming · answered");
    expect(callOutcome(makeCall({ disposition: "missed" }))).toBe(
      "Incoming · missed",
    );
    expect(
      callOutcome(makeCall({ direction: "outgoing", disposition: "missed" })),
    ).toBe("Outgoing · no answer");
    expect(
      callOutcome(makeCall({ direction: "outgoing", disposition: "busy" })),
    ).toBe("Outgoing · busy");
    expect(callOutcome(makeCall({ disposition: "failed" }))).toBe(
      "Incoming · didn't connect",
    );
  });
});

describe("callOutcome with a reason", () => {
  const missed = (overrides: Partial<CallRecord>) =>
    callOutcome(makeCall({ disposition: "missed", ...overrides }));

  it("says the phone couldn't be reached", () => {
    expect(
      missed({ reason: "phone_unreachable", sent_to_voicemail: true }),
    ).toBe("Incoming · couldn't reach the phone, sent to voicemail");
    expect(missed({ reason: "phone_unreachable" })).toBe(
      "Incoming · couldn't reach the phone",
    );
  });

  it("says the call came after hours", () => {
    expect(missed({ reason: "after_hours", sent_to_voicemail: true })).toBe(
      "Incoming · after hours, sent to voicemail",
    );
    expect(missed({ reason: "after_hours" })).toBe("Incoming · after hours");
  });

  it("says the caller is not on the list", () => {
    expect(missed({ reason: "not_on_list", sent_to_voicemail: true })).toBe(
      "Incoming · not on the list, sent to voicemail",
    );
  });

  it("says voicemail took it when that is all that is known", () => {
    expect(missed({ sent_to_voicemail: true })).toBe(
      "Incoming · sent to voicemail",
    );
  });

  it("leaves answered and outgoing calls as they were", () => {
    expect(callOutcome(makeCall({ reason: null }))).toBe("Incoming · answered");
    expect(
      callOutcome(makeCall({ direction: "outgoing", disposition: "missed" })),
    ).toBe("Outgoing · no answer");
  });
});

describe("callDuration", () => {
  it("rounds to the unit a person would say", () => {
    expect(callDuration(0)).toBe("—");
    expect(callDuration(45)).toBe("45 sec");
    expect(callDuration(18 * 60 + 10)).toBe("18 min");
    expect(callDuration(65 * 60)).toBe("1 hr 5 min");
    expect(callDuration(120 * 60)).toBe("2 hr");
  });
});

describe("call times in the phone's timezone", () => {
  const TZ = "America/Denver";
  // 2026-03-04 16:12 in Denver (UTC-7).
  const NOW = new Date("2026-03-04T23:12:00Z");

  it("shows the time of day", () => {
    expect(callTime("2026-03-04T23:12:00Z", TZ)).toBe("4:12 PM");
  });

  it("names today, yesterday and earlier days by the phone's calendar", () => {
    // 05:30 UTC on the 4th is still the evening of the 3rd in Denver.
    expect(callDay("2026-03-04T15:00:00Z", TZ, NOW)).toBe("Today");
    expect(callDay("2026-03-04T05:30:00Z", TZ, NOW)).toBe("Yesterday");
    expect(callDay("2026-03-02T18:00:00Z", TZ, NOW)).toBe("Monday, Mar 2");
  });

  it("shows the time for today's calls and the day for older ones", () => {
    expect(callWhen("2026-03-04T15:05:00Z", TZ, NOW)).toBe("8:05 AM");
    expect(callWhen("2026-03-04T05:30:00Z", TZ, NOW)).toBe("Yesterday");
  });

  it("groups consecutive calls by day", () => {
    const groups = groupCallsByDay(
      [
        makeCall({ id: "a", date: "2026-03-04T22:00:00Z" }),
        makeCall({ id: "b", date: "2026-03-04T15:00:00Z" }),
        makeCall({ id: "c", date: "2026-03-04T05:30:00Z" }),
      ],
      TZ,
      NOW,
    );
    expect(groups.map((g) => [g.day, g.calls.map((c) => c.id)])).toEqual([
      ["Today", ["a", "b"]],
      ["Yesterday", ["c"]],
    ]);
  });

  it("falls back to the browser's zone for an unknown timezone", () => {
    expect(() => callTime("2026-03-04T23:12:00Z", "Not/AZone")).not.toThrow();
  });
});
