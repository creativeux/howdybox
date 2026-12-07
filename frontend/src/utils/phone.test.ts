import { describe, expect, it } from "vitest";
import { formatPhoneNumber, phoneName } from "./phone";

describe("formatPhoneNumber", () => {
  it("formats 10-digit number", () => {
    expect(formatPhoneNumber("5551234567")).toBe("(555) 123-4567");
  });

  it("formats 11-digit number starting with 1", () => {
    expect(formatPhoneNumber("15551234567")).toBe("(555) 123-4567");
  });

  it("strips non-digit characters before formatting", () => {
    expect(formatPhoneNumber("(555) 123-4567")).toBe("(555) 123-4567");
  });

  it("passes through international numbers", () => {
    expect(formatPhoneNumber("+44 20 7946 0958")).toBe("+44 20 7946 0958");
  });

  it("passes through empty string", () => {
    expect(formatPhoneNumber("")).toBe("");
  });

  it("passes through non-numeric strings", () => {
    expect(formatPhoneNumber("Unknown")).toBe("Unknown");
  });

  it("passes through short numbers", () => {
    expect(formatPhoneNumber("911")).toBe("911");
  });

  it("formats a SIP caller id, using the bracketed number", () => {
    expect(formatPhoneNumber('"WIRELESS CALLER" <3035550199>')).toBe(
      "(303) 555-0199",
    );
  });

  it("formats a SIP caller id even when the display name has digits", () => {
    expect(formatPhoneNumber('"+13035550199" <3035550199>')).toBe(
      "(303) 555-0199",
    );
  });
});

describe("phoneName", () => {
  it("prefers the household's name, then the carrier's note, then a default", () => {
    expect(
      phoneName({ friendly_name: "Playroom", description: "DENVER, CO" }),
    ).toBe("Playroom");
    expect(phoneName({ friendly_name: "", description: "DENVER, CO" })).toBe(
      "DENVER, CO",
    );
    expect(phoneName({ description: "" })).toBe("Your phone");
  });
});
