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

  it.each([
    ["the adapter's state is not known", { connected: null }],
    ["the route for calls is not known", { callsUnreachable: null }],
  ] as const)(
    "still raises what is known from the rules and the balance when %s",
    (_label, unknown) => {
      const contact = phoneHealth({
        ...OK,
        ...unknown,
        missingEmergencyContact: true,
      });
      expect(contact.kind).toBe("no_emergency_contact");
      expect(contact.action).toEqual({
        label: "Add an emergency contact",
        to: "/controls",
      });
      // The header pill stays up.
      expect(needsAttention(contact)).toBe(true);

      const low = phoneHealth({ ...OK, ...unknown, balance: "2.00" });
      expect(low.kind).toBe("balance_low");
      expect(needsAttention(low)).toBe(true);

      const flagged = phoneHealth({ ...OK, ...unknown, balanceIsLow: true });
      expect(flagged.kind).toBe("balance_low");
    },
  );

  it("does not say calls work in a warning when the phone could not be checked, and says it could not", () => {
    const contact = phoneHealth({
      ...OK,
      connected: null,
      missingEmergencyContact: true,
    });
    expect(contact.detail).toBe(
      "Outside your set hours, no one can reach the phone. We couldn't check the phone itself just now.",
    );
    const low = phoneHealth({ ...OK, callsUnreachable: null, balance: "2.00" });
    expect(low.detail).toBe(
      "Calls stop when the balance reaches zero. We couldn't check the phone itself just now.",
    );
    for (const health of [contact, low]) {
      expect(health.detail).not.toMatch(/calls work/i);
    }
    // With the phone checked, the warnings keep saying what still works.
    expect(
      phoneHealth({ ...OK, missingEmergencyContact: true }).detail,
    ).toMatch(/^Calls work during your set hours\./);
    expect(phoneHealth({ ...OK, balance: "2.00" }).detail).toMatch(
      /^Calls work for now\./,
    );
  });

  describe("when only the rules failed to load and the phone was checked", () => {
    const RULES_FAILED = { ring: { kind: "unknown" } } as const;

    it("never says ready, and does not say the phone could not be checked", () => {
      const health = phoneHealth({ ...OK, ...RULES_FAILED });
      expect(health).toEqual({
        kind: "unknown",
        tone: "info",
        title: "We couldn't check your phone's hours just now.",
        detail: "That doesn't mean anything is wrong with the phone.",
        action: { label: "Try again" },
      });
      expect(needsAttention(health)).toBe(false);
    });

    it("mentions a low balance without saying the phone could not be checked", () => {
      for (const low of [{ balance: "2.00" }, { balanceIsLow: true }]) {
        const health = phoneHealth({ ...OK, ...RULES_FAILED, ...low });
        expect(health.kind).toBe("balance_low");
        expect(health.detail).toBe("Calls stop when the balance reaches zero.");
      }
    });

    it("gives no warning about an emergency contact from rules it does not have", () => {
      const health = phoneHealth({
        ...OK,
        ...RULES_FAILED,
        missingEmergencyContact: true,
      });
      expect(health.kind).toBe("unknown");
      expect(health.title).not.toMatch(/ring through/i);
      expect(needsAttention(health)).toBe(false);
    });

    it("still says the phone could not be checked when that is also true", () => {
      expect(
        phoneHealth({ ...OK, ...RULES_FAILED, connected: null }).title,
      ).toBe("We couldn't check your phone just now.");
      expect(
        phoneHealth({
          ...OK,
          ...RULES_FAILED,
          callsUnreachable: null,
          balance: "2.00",
        }).detail,
      ).toBe(
        "Calls stop when the balance reaches zero. We couldn't check the phone itself just now.",
      );
    });
  });

  it("puts what is known to be broken ahead of what is not known", () => {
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
    [
      { carrierReachable: false, connected: null },
      "carrier_unreachable",
      "external",
    ],
    [
      { carrierReachable: false, callsUnreachable: null },
      "carrier_unreachable",
      "external",
    ],
    // It answered about the phone itself: only the quick check was slow.
    [{ carrierReachable: false }, "ready", "success"],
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
      kind({ ...everything, connected: true, callsUnreachable: null }),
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
      phoneHealth({ ...OK, carrierReachable: false, connected: null }).action,
    ).toBeUndefined();
  });

  it("asks for attention on warnings and dangers only", () => {
    expect(needsAttention(phoneHealth({ ...OK, connected: false }))).toBe(true);
    expect(needsAttention(phoneHealth({ ...OK, balance: "2" }))).toBe(true);
    expect(
      needsAttention(
        phoneHealth({ ...OK, carrierReachable: false, connected: null }),
      ),
    ).toBe(false);
    expect(needsAttention(phoneHealth({ ...OK, isChecking: true }))).toBe(
      false,
    );
  });
});
