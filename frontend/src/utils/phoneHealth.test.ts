import { describe, expect, it } from "vitest";
import {
  needsAttention,
  phoneHealth,
  type PhoneHealthInputs,
} from "./phoneHealth";

const OK: PhoneHealthInputs = {
  isChecking: false,
  serverReachable: true,
  carrierReachable: true,
  connected: true,
  callsUnreachable: false,
  missingEmergencyContact: false,
  balance: "25.00",
  ring: { kind: "ringing", until: 1200 },
};

const kind = (overrides: Partial<PhoneHealthInputs>) =>
  phoneHealth({ ...OK, ...overrides }).kind;

describe("phoneHealth", () => {
  it("is calm when everything works", () => {
    const health = phoneHealth(OK);
    expect(health).toEqual({
      kind: "ready",
      tone: "success",
      title: "Your phone is ready to use.",
    });
    expect(needsAttention(health)).toBe(false);
  });

  it("says when the phone is ready but quiet", () => {
    const health = phoneHealth({ ...OK, ring: { kind: "quiet", until: 420 } });
    expect(health.title).toBe("Your phone is ready. It's quiet until 7:00 AM.");
    expect(health.tone).toBe("success");
  });

  it("treats a hidden balance as fine", () => {
    expect(kind({ balance: null })).toBe("ready");
  });

  it.each([
    ["the adapter's state is not known", { connected: null }],
    ["the route for calls is not known", { callsUnreachable: null }],
    ["the hours could not be loaded", { ring: { kind: "unknown" } }],
  ] as const)("never says ready when %s", (_label, overrides) => {
    const health = phoneHealth({ ...OK, ...overrides });
    expect(health).toEqual({
      kind: "unknown",
      tone: "info",
      title: "We couldn't check your phone just now.",
      detail: "That doesn't mean anything is wrong with the phone.",
      action: { label: "Try again" },
    });
    // Calm, not alarming: no pill in the header.
    expect(needsAttention(health)).toBe(false);
  });

  it("does not let a warning that says calls work hide that nothing is known", () => {
    expect(kind({ connected: null, missingEmergencyContact: true })).toBe(
      "unknown",
    );
    expect(kind({ callsUnreachable: null, balance: "2.00" })).toBe("unknown");
    // What is known to be broken still comes first.
    expect(kind({ connected: null, balance: "0.00" })).toBe("balance_empty");
    expect(kind({ connected: false, callsUnreachable: null })).toBe(
      "not_connected",
    );
  });

  it("says there is no phone rather than that one is ready", () => {
    const health = phoneHealth({
      ...OK,
      hasPhone: false,
      connected: null,
      callsUnreachable: null,
    });
    expect(health.kind).toBe("no_phone");
    expect(needsAttention(health)).toBe(false);
  });

  it("names the day the quiet ends when it is not today", () => {
    expect(
      phoneHealth({
        ...OK,
        ring: { kind: "quiet", until: 420, day: { ahead: 3, name: "Monday" } },
      }).title,
    ).toBe("Your phone is ready. It's quiet until Monday 7:00 AM.");
  });

  it.each([
    [{ serverReachable: false }, "server_unreachable", "danger"],
    [{ connected: false }, "not_connected", "danger"],
    [{ callsUnreachable: true }, "calls_not_reaching", "danger"],
    [{ carrierReachable: false }, "carrier_unreachable", "external"],
    [{ balance: "0.00" }, "balance_empty", "danger"],
    [{ balance: "-1.50" }, "balance_empty", "danger"],
    [{ missingEmergencyContact: true }, "no_emergency_contact", "warning"],
    [{ balance: "4.12" }, "balance_low", "warning"],
    [{ isChecking: true }, "checking", "info"],
  ] as const)("reports %o as %s", (overrides, expectedKind, tone) => {
    const health = phoneHealth({ ...OK, ...overrides });
    expect(health.kind).toBe(expectedKind);
    expect(health.tone).toBe(tone);
  });

  it("takes the server's word on a low balance when it gives one", () => {
    expect(kind({ balance: "8.00", balanceIsLow: true })).toBe("balance_low");
    expect(kind({ balance: "4.00", balanceIsLow: false })).toBe("ready");
    expect(kind({ balance: "0.00", balanceIsLow: true })).toBe("balance_empty");
  });

  it("shows only the most serious thing", () => {
    const everything: Partial<PhoneHealthInputs> = {
      connected: false,
      callsUnreachable: true,
      carrierReachable: false,
      missingEmergencyContact: true,
      balance: "1.00",
      ring: { kind: "quiet", until: 420 },
    };
    expect(kind({ ...everything, serverReachable: false })).toBe(
      "server_unreachable",
    );
    expect(kind(everything)).toBe("not_connected");
    expect(kind({ ...everything, connected: true })).toBe("calls_not_reaching");
    expect(
      kind({ ...everything, connected: true, callsUnreachable: false }),
    ).toBe("carrier_unreachable");
    expect(
      kind({
        missingEmergencyContact: true,
        balance: "1.00",
        ring: { kind: "quiet", until: 420 },
      }),
    ).toBe("no_emergency_contact");
    expect(kind({ balance: "1.00", ring: { kind: "quiet", until: 420 } })).toBe(
      "balance_low",
    );
  });

  it("gives every problem that can be fixed one action", () => {
    expect(phoneHealth({ ...OK, connected: false }).action).toEqual({
      label: "See how to fix it",
      to: "/settings/help",
    });
    expect(phoneHealth({ ...OK, serverReachable: false }).action).toEqual({
      label: "Try again",
    });
    expect(phoneHealth({ ...OK, balance: "2" }).action?.to).toBe(
      "/settings/service",
    );
    expect(
      phoneHealth({ ...OK, missingEmergencyContact: true }).action?.to,
    ).toBe("/controls");
    // Nothing the family can do about the carrier being down.
    expect(
      phoneHealth({ ...OK, carrierReachable: false }).action,
    ).toBeUndefined();
  });

  it("asks for attention on warnings and dangers only", () => {
    expect(needsAttention(phoneHealth({ ...OK, connected: false }))).toBe(true);
    expect(needsAttention(phoneHealth({ ...OK, balance: "2" }))).toBe(true);
    expect(
      needsAttention(phoneHealth({ ...OK, carrierReachable: false })),
    ).toBe(false);
    expect(needsAttention(phoneHealth({ ...OK, isChecking: true }))).toBe(
      false,
    );
  });
});
