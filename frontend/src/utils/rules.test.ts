import { describe, expect, it } from "vitest";
import type {
  ContactResponse,
  ControlsStatusResponse,
} from "../types/parental-controls";
import { rulesState, whoCanCall } from "./rules";

function contact(id: string, emergency = false): ContactResponse {
  return {
    id,
    phone_number: "3035550100",
    display_name: `Person ${id}`,
    emergency,
    created_at: "2026-01-01T00:00:00Z",
  };
}

function controls(
  overrides: Partial<ControlsStatusResponse> = {},
): ControlsStatusResponse {
  return {
    did: "3035550142",
    enabled: true,
    lock_international: true,
    voicemail_id: "",
    after_hours_action: "voicemail",
    allow_all_callers: false,
    timezone: "America/Denver",
    contacts: [],
    schedules: [],
    ...overrides,
  };
}

describe("whoCanCall", () => {
  it("is anyone when controls are off, unknown, or open to all callers", () => {
    expect(whoCanCall(undefined)).toBe("Anyone");
    expect(whoCanCall(controls({ enabled: false }))).toBe("Anyone");
    expect(whoCanCall(controls({ allow_all_callers: true }))).toBe("Anyone");
  });

  it("counts people and those who always ring", () => {
    expect(whoCanCall(controls())).toBe("No one yet");
    expect(whoCanCall(controls({ contacts: [contact("a")] }))).toBe("1 person");
    expect(
      whoCanCall(controls({ contacts: [contact("a"), contact("b", true)] })),
    ).toBe("2 people, 1 always rings");
    expect(
      whoCanCall(
        controls({
          contacts: [
            contact("a"),
            contact("b", true),
            contact("c", true),
            contact("d"),
          ],
        }),
      ),
    ).toBe("4 people, 2 always ring");
  });
});

describe("rulesState", () => {
  const query = {
    data: undefined,
    isLoading: false,
    isError: false,
    isNotConfigured: false,
  };

  it("tells a failed load apart from a phone with no controls", () => {
    // 404: controls were never turned on, so "Anyone" is the truth.
    expect(rulesState({ ...query, isError: true, isNotConfigured: true })).toBe(
      "none",
    );
    // Anything else says nothing about the rules.
    expect(rulesState({ ...query, isError: true })).toBe("failed");
  });

  it("is loading until an answer arrives, then loaded", () => {
    expect(rulesState({ ...query, isLoading: true })).toBe("loading");
    expect(rulesState({ ...query, data: controls() })).toBe("loaded");
  });

  it("keeps rules already loaded when a later refresh fails", () => {
    expect(rulesState({ ...query, data: controls(), isError: true })).toBe(
      "loaded",
    );
  });
});
