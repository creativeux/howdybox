import { describe, expect, it } from "vitest";
import type { CallRecord } from "../hooks/useCallLog";
import { FRESH_DAYS, firstRing, isFreshSetup } from "./firstRing";

const NOW = new Date("2026-03-10T12:00:00Z");
const ACTIVATED = "2026-03-04T12:00:00Z";

function call(id: string, date: string, overrides: Partial<CallRecord> = {}) {
  return {
    id,
    date,
    direction: "incoming",
    phone_number: "7205550164",
    caller_id: "7205550164",
    contact_name: null,
    disposition: "answered",
    duration_seconds: 60,
    duration_display: "1m 0s",
    ...overrides,
  } as CallRecord;
}

describe("firstRing", () => {
  it("is the earliest answered incoming call since setup", () => {
    const calls = [
      call("later", "2026-03-06T10:00:00Z"),
      call("first", "2026-03-05T09:00:00Z"),
      call("before-setup", "2026-03-03T09:00:00Z"),
    ];
    expect(firstRing(calls, ACTIVATED, NOW)?.id).toBe("first");
  });

  it("ignores calls out, and calls nobody answered", () => {
    const calls = [
      call("out", "2026-03-05T09:00:00Z", { direction: "outgoing" }),
      call("missed", "2026-03-05T10:00:00Z", { disposition: "missed" }),
    ];
    expect(firstRing(calls, ACTIVATED, NOW)).toBeNull();
  });

  it("is nothing for a phone set up long ago, or at an unknown time", () => {
    const calls = [call("a", "2026-03-05T09:00:00Z")];
    expect(firstRing(calls, "2026-01-01T00:00:00Z", NOW)).toBeNull();
    expect(firstRing(calls, null, NOW)).toBeNull();
    expect(firstRing(calls, "not a date", NOW)).toBeNull();
    expect(firstRing(undefined, ACTIVATED, NOW)).toBeNull();
  });

  it("uses one window for both asking and answering", () => {
    const daysAgo = (days: number) =>
      new Date(NOW.getTime() - days * 86_400_000).toISOString();
    expect(isFreshSetup(daysAgo(FRESH_DAYS), NOW)).toBe(true);
    expect(isFreshSetup(daysAgo(FRESH_DAYS + 1), NOW)).toBe(false);
    expect(isFreshSetup(null, NOW)).toBe(false);
    expect(isFreshSetup("not a date", NOW)).toBe(false);

    const calls = [call("a", daysAgo(1))];
    expect(firstRing(calls, daysAgo(FRESH_DAYS), NOW)?.id).toBe("a");
    expect(firstRing(calls, daysAgo(FRESH_DAYS + 1), NOW)).toBeNull();
  });
});
