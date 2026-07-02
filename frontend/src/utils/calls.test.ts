import { afterEach, describe, expect, it, vi } from "vitest";
import type { CallRecord } from "../hooks/useCallLog";
import { callerDisplay, relativeTime } from "./calls";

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

describe("relativeTime", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("treats a UTC 'Z' timestamp as an absolute instant", () => {
    // 90 minutes after the call's UTC instant — must read as "1h ago"
    // regardless of the host timezone, since the string is absolute UTC.
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-03-04T16:02:00Z"));
    expect(relativeTime("2026-03-04T14:32:00Z")).toBe("1h ago");
  });

  it("renders recent calls as 'just now'", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-03-04T14:32:30Z"));
    expect(relativeTime("2026-03-04T14:32:00Z")).toBe("just now");
  });

  it("returns the input when it cannot be parsed", () => {
    expect(relativeTime("not-a-date")).toBe("not-a-date");
  });
});
