import { afterEach, describe, expect, it, vi } from "vitest";
import { relativeTime } from "./calls";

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
