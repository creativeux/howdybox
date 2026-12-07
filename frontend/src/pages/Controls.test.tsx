import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ContactResponse,
  ControlsStatusResponse,
} from "../types/parental-controls";
import { Controls } from "./Controls";

const DID = "3035550142";

type Options = { onSuccess?: () => void; onError?: () => void } | undefined;
/** A stand-in for a mutation's `mutate` that succeeds or fails at once. */
function mutation() {
  const state = { fails: false };
  const fn = vi.fn((_value?: unknown, options?: Options) => {
    if (state.fails) options?.onError?.();
    else options?.onSuccess?.();
  });
  return Object.assign(fn, { state });
}

const h = vi.hoisted(() => ({
  hasPhone: true as boolean | undefined,
  controls: {} as Record<string, unknown>,
  contacts: {} as Record<string, unknown>,
  voicemails: [] as { mailbox: string; name: string }[],
  m: {} as Record<string, ReturnType<typeof vi.fn>>,
  enableError: null as Error | null,
}));

vi.mock("../components/SetupPrompt", () => ({
  SetupPrompt: () => <p>Setup prompt</p>,
}));
vi.mock("../hooks/useHasPhone", () => ({ useHasPhone: () => h.hasPhone }));
vi.mock("../hooks/useSelectedPhone", () => ({
  useSelectedPhone: () => ({
    dids: [{ did: "3035550142", description: "Kitchen rotary" }],
    isLoading: false,
    selectedDid: "3035550142",
    setSelectedDid: () => {},
  }),
}));
vi.mock("../hooks/useParentalControls", () => ({
  useParentalControls: () => h.controls,
  useEnableControls: () => ({
    enable: h.m.enable,
    isPending: false,
    error: h.enableError,
  }),
  useDisableControls: () => ({ disable: h.m.disable, isPending: false }),
  useSetAfterHoursAction: () => ({ setAfterHoursAction: h.m.afterHours }),
  useSetAllowAllCallers: () => ({ setAllowAllCallers: h.m.allowAll }),
  useSetLockInternational: () => ({ setLockInternational: h.m.lockIntl }),
  useVoicemails: () => ({ data: h.voicemails, isLoading: false }),
}));
vi.mock("../hooks/useAllowedContacts", () => ({
  useAllowedContacts: () => h.contacts,
  useAddContact: () => ({ addContact: h.m.addContact, isPending: false }),
  useRemoveContact: () => ({
    removeContact: h.m.removeContact,
    isPending: false,
  }),
  useSetContactEmergency: () => ({ setEmergency: h.m.setEmergency }),
  useSupportedTimezones: () => ({
    data: [{ id: "America/Denver", label: "Mountain Time" }],
  }),
}));
vi.mock("../hooks/usePhoneSchedule", async (original) => ({
  ...(await original<typeof import("../hooks/usePhoneSchedule")>()),
  useSetSchedules: () => ({ setSchedules: h.m.setSchedules }),
  useRemoveSchedules: () => ({ removeSchedules: h.m.removeSchedules }),
}));

const MOM: ContactResponse = {
  id: "c1",
  display_name: "Mom",
  phone_number: "3035550117",
  emergency: true,
  created_at: "2026-01-01T00:00:00Z",
};
const DAD: ContactResponse = {
  id: "c2",
  display_name: "Dad",
  phone_number: "3035550121",
  emergency: true,
  created_at: "2026-01-01T00:00:00Z",
};
const GRANDMA: ContactResponse = {
  id: "c3",
  display_name: "Grandma Jo",
  phone_number: "7205550164",
  emergency: false,
  created_at: "2026-01-01T00:00:00Z",
};

function load(
  overrides: Partial<ControlsStatusResponse> = {},
  contacts: ContactResponse[] = [MOM, DAD, GRANDMA],
) {
  const data: ControlsStatusResponse = {
    did: DID,
    enabled: true,
    lock_international: true,
    voicemail_id: "101",
    after_hours_action: "voicemail",
    allow_all_callers: false,
    timezone: "America/Denver",
    contacts,
    schedules: [
      { schedule_type: "weekday", active_start: "07:00", active_end: "20:00" },
      { schedule_type: "weekend", active_start: "08:00", active_end: "21:00" },
    ],
    ...overrides,
  };
  h.controls = {
    data,
    isLoading: false,
    isError: false,
    isNotConfigured: false,
    refetch: vi.fn(),
  };
  h.contacts = {
    data: { contacts, total: contacts.length },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  };
}

function renderControls(at = "/controls") {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Controls />
    </MemoryRouter>,
  );
}

const dialog = () => screen.getByRole("alertdialog");
const FAILED = /couldn't save that, so it's back to how it was/i;

beforeEach(() => {
  window.localStorage.clear();
  h.hasPhone = true;
  h.enableError = null;
  h.voicemails = [];
  h.m = {
    enable: mutation(),
    disable: mutation(),
    afterHours: mutation(),
    allowAll: mutation(),
    lockIntl: mutation(),
    addContact: mutation(),
    removeContact: mutation(),
    setEmergency: mutation(),
    setSchedules: mutation(),
    removeSchedules: mutation(),
  };
  load();
});

afterEach(() => {
  vi.useRealTimers();
});

function fail(name: string) {
  (h.m[name] as ReturnType<typeof mutation>).state.fails = true;
}

describe("Controls: before the rules can be shown", () => {
  it("shows the setup prompt when there is no phone yet", () => {
    h.hasPhone = false;
    renderControls();
    expect(screen.getByText("Setup prompt")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Controls" })).toBeNull();
  });

  it("says it is loading", () => {
    h.controls = { data: undefined, isLoading: true, isError: false };
    renderControls();
    expect(screen.getByRole("status")).toHaveTextContent("Loading controls");
  });

  it("offers to try again when the controls do not load", async () => {
    const refetch = vi.fn();
    h.controls = { data: undefined, isError: true, refetch };
    renderControls();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We couldn't load your controls.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refetch).toHaveBeenCalled();
  });

  it("turns controls on for a phone that never had them, with the chosen voicemail box", async () => {
    h.controls = { data: undefined, isError: true, isNotConfigured: true };
    h.voicemails = [
      { mailbox: "101", name: "Home" },
      { mailbox: "102", name: "Office" },
    ];
    renderControls();
    expect(
      screen.getByRole("heading", { name: "Turn on controls for this phone" }),
    ).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "Turn on controls" }),
    );
    expect(h.m.enable).toHaveBeenLastCalledWith({ voicemail_id: undefined });

    await userEvent.selectOptions(
      screen.getByLabelText("Voicemail box"),
      "Office (102)",
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Turn on controls" }),
    );
    expect(h.m.enable).toHaveBeenLastCalledWith({ voicemail_id: "102" });
  });

  it("explains what to do when turning on fails", () => {
    h.controls = { data: undefined, isError: true, isNotConfigured: true };
    h.enableError = new Error("multiple_voicemails");
    renderControls();
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("We couldn't turn on controls.");
    expect(alert).not.toHaveTextContent("multiple_voicemails");
  });
});

describe("Controls: turning everything on or off", () => {
  it("asks before turning controls off", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("switch", { name: "Use controls" }));
    expect(h.m.disable).not.toHaveBeenCalled();
    expect(dialog()).toHaveTextContent("Turn off controls?");

    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Turn off" }),
    );
    expect(h.m.disable).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("switch", { name: "Use controls" }),
    ).toHaveAttribute("aria-checked", "false");
  });

  it("turns controls back on without asking", async () => {
    load({ enabled: false });
    renderControls();
    await userEvent.click(screen.getByRole("switch", { name: "Use controls" }));
    expect(h.m.enable).toHaveBeenCalledWith({}, expect.anything());
    expect(
      screen.getByRole("switch", { name: "Use controls" }),
    ).toHaveAttribute("aria-checked", "true");
  });
});

describe("Controls: who can call", () => {
  it("lists each person with their number and marks who always rings", () => {
    renderControls();
    expect(
      screen.getByRole("button", {
        name: /Mom.*\(303\) 555-0117.*Always rings/,
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Grandma Jo.*\(720\) 555-0164$/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/911 always works/)).toBeInTheDocument();
  });

  it("says so when no one is on the list", () => {
    load({}, []);
    renderControls();
    expect(screen.getByText(/No one is on the list yet/)).toBeInTheDocument();
  });

  it("offers to try again when the list does not load", async () => {
    const refetch = vi.fn();
    h.contacts = { data: undefined, isError: true, refetch };
    renderControls();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We couldn't load the list.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refetch).toHaveBeenCalled();
  });

  it("opens the add form with a caller's number when arriving from a call", () => {
    renderControls("/controls?add=3035550190");
    expect(screen.getByLabelText("Phone number")).toHaveValue("3035550190");
    expect(screen.getByLabelText("Name")).toHaveValue("");
  });

  it("opens nothing for a caller with no usable number", () => {
    renderControls("/controls?add=anonymous");
    expect(screen.queryByLabelText("Phone number")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Add someone" }),
    ).toBeInTheDocument();
  });

  it("opens nothing for a number too short to call", () => {
    renderControls("/controls?add=5550190");
    expect(screen.queryByLabelText("Phone number")).not.toBeInTheDocument();
  });

  it("forgets a caller to add when controls are not on for the phone", () => {
    h.controls = { data: undefined, isError: true, isNotConfigured: true };
    const tree = () => (
      <MemoryRouter initialEntries={["/controls?add=3035550190"]}>
        <Controls />
      </MemoryRouter>
    );
    const { rerender } = render(tree());
    expect(
      screen.getByRole("heading", { name: "Turn on controls for this phone" }),
    ).toBeInTheDocument();

    // Controls are turned on later: the form must not spring open.
    load();
    rerender(tree());
    expect(
      screen.getByRole("button", { name: "Add someone" }),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Phone number")).not.toBeInTheDocument();
  });

  it("takes only digits from the address bar", () => {
    renderControls("/controls?add=%3Cb%3E303-555-0190");
    expect(screen.getByLabelText("Phone number")).toHaveValue("3035550190");
  });

  it("adds someone", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.type(screen.getByLabelText("Name"), "  Theo's house ");
    await userEvent.type(screen.getByLabelText("Phone number"), "3035550190");
    await userEvent.click(screen.getByRole("switch", { name: "Always rings" }));
    await userEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(h.m.addContact).toHaveBeenCalledWith(
      {
        display_name: "Theo's house",
        phone_number: "3035550190",
        emergency: true,
      },
      expect.anything(),
    );
    expect(screen.getByText("Theo's house was added.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("asks for a name and a number before adding", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(h.m.addContact).not.toHaveBeenCalled();
    expect(screen.getByText("Enter a name.")).toBeInTheDocument();
    expect(
      screen.getByText("Enter a phone number, with its area code."),
    ).toBeInTheDocument();
  });

  it("asks for the area code when the number is too short", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.type(screen.getByLabelText("Name"), "Theo");
    await userEvent.type(screen.getByLabelText("Phone number"), "555-0177");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(h.m.addContact).not.toHaveBeenCalled();
    expect(
      screen.getByText("That number looks too short. Include the area code."),
    ).toBeInTheDocument();
  });

  it("says so when the number is longer than any caller id", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.type(screen.getByLabelText("Name"), "Theo");
    await userEvent.type(
      screen.getByLabelText("Phone number"),
      "1 303 555 0177 01770",
    );
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(h.m.addContact).not.toHaveBeenCalled();
    expect(
      screen.getByText("That number looks too long. Check it and try again."),
    ).toBeInTheDocument();
  });

  it("keeps the form open and says what to check when adding fails", async () => {
    fail("addContact");
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.type(screen.getByLabelText("Name"), "Theo");
    await userEvent.type(screen.getByLabelText("Phone number"), "3035550177");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(screen.getByText("We couldn't add Theo.")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Theo");
  });

  it("closes the form on Cancel without adding", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("Name")).toBeNull();
    expect(h.m.addContact).not.toHaveBeenCalled();
  });

  it("asks before removing someone, and removes only on confirm", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(
      screen.getByRole("button", { name: "Remove Grandma Jo" }),
    );
    expect(dialog()).toHaveTextContent("Remove Grandma Jo?");
    expect(dialog()).toHaveTextContent(
      "Calls from Grandma Jo will go to voicemail",
    );

    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Cancel" }),
    );
    expect(h.m.removeContact).not.toHaveBeenCalled();

    await userEvent.click(
      screen.getByRole("button", { name: "Remove Grandma Jo" }),
    );
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Remove" }),
    );
    expect(h.m.removeContact).toHaveBeenCalledWith("c3", expect.anything());
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByText("Grandma Jo was removed.")).toBeInTheDocument();
  });

  it("moves focus to Add someone after a removal, not to the page", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(
      screen.getByRole("button", { name: "Remove Grandma Jo" }),
    );
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Remove" }),
    );
    expect(screen.getByRole("button", { name: "Add someone" })).toHaveFocus();
  });

  it("moves focus to the list's heading when the add form is open", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: "Add someone" }));
    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(
      screen.getByRole("button", { name: "Remove Grandma Jo" }),
    );
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Remove" }),
    );
    expect(screen.getByRole("heading", { name: "Who can call" })).toHaveFocus();
  });

  it("announces a removal in a status that was already in the page", async () => {
    renderControls();
    const list = screen
      .getByRole("heading", { name: "Who can call" })
      .closest("section") as HTMLElement;
    const status = within(list)
      .getAllByRole("status")
      .find((node) => node.tagName === "P") as HTMLElement;
    expect(status).toBeEmptyDOMElement();

    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(
      screen.getByRole("button", { name: "Remove Grandma Jo" }),
    );
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Remove" }),
    );
    expect(status).toHaveTextContent("Grandma Jo was removed.");
  });

  it("says the person is still on the list when removing fails", async () => {
    fail("removeContact");
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(
      screen.getByRole("button", { name: "Remove Grandma Jo" }),
    );
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Remove" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We couldn't remove Grandma Jo, so they are still on the list.",
    );
  });

  it("makes someone always ring, and saves at once", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(screen.getByRole("switch", { name: "Always rings" }));
    expect(h.m.setEmergency).toHaveBeenCalledWith(
      { contactId: "c3", emergency: true },
      expect.anything(),
    );
    expect(
      within(
        screen.getByRole("group", { name: "Change Grandma Jo" }),
      ).getByText("Saved."),
    ).toBeInTheDocument();
  });

  it("stops someone always ringing without asking while another person still does", async () => {
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Dad/ }));
    await userEvent.click(screen.getByRole("switch", { name: "Always rings" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(h.m.setEmergency).toHaveBeenCalledWith(
      { contactId: "c2", emergency: false },
      expect.anything(),
    );
  });

  it("asks before removing the last emergency contact and says what changes", async () => {
    load({}, [MOM, GRANDMA]);
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Mom/ }));
    await userEvent.click(screen.getByRole("switch", { name: "Always rings" }));
    expect(h.m.setEmergency).not.toHaveBeenCalled();
    expect(dialog()).toHaveTextContent("Remove Mom as an emergency contact?");
    expect(dialog()).toHaveTextContent(
      "No one will be set to always ring through.",
    );
    expect(dialog()).toHaveTextContent("911 always works.");

    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Remove" }),
    );
    expect(h.m.setEmergency).toHaveBeenCalledWith(
      { contactId: "c1", emergency: false },
      expect.anything(),
    );
  });

  it("puts the switch back and says why when the change does not save", async () => {
    fail("setEmergency");
    renderControls();
    await userEvent.click(screen.getByRole("button", { name: /Grandma Jo/ }));
    await userEvent.click(screen.getByRole("switch", { name: "Always rings" }));
    expect(
      screen.getByRole("switch", { name: "Always rings" }),
    ).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("alert")).toHaveTextContent(FAILED);
  });
});

describe("Controls: when it rings", () => {
  const weekdayStart = () =>
    screen.getByRole("slider", { name: "Weekdays: phone starts ringing" });
  const hoursSwitch = () =>
    screen.getByRole("switch", { name: "Use these hours" });

  it("shows the saved hours and the phone's timezone", () => {
    renderControls();
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
    expect(
      screen.getByRole("slider", { name: "Weekends: phone stops ringing" }),
    ).toHaveAttribute("aria-valuetext", "9:00 PM");
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "true");
    expect(
      screen.getByText(/Hours are in Mountain Time\./),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Settings, Your phone" }),
    ).toHaveAttribute("href", "/settings/phone");
  });

  it("saves once, a moment after the last change, with both sets of hours", () => {
    vi.useFakeTimers();
    renderControls();
    fireEvent.keyDown(weekdayStart(), { key: "ArrowRight" });
    fireEvent.keyDown(weekdayStart(), { key: "ArrowRight" });
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:30 AM");
    expect(h.m.setSchedules).not.toHaveBeenCalled();

    act(() => vi.advanceTimersByTime(600));
    expect(h.m.setSchedules).toHaveBeenCalledTimes(1);
    expect(h.m.setSchedules).toHaveBeenCalledWith(
      [
        {
          schedule_type: "weekday",
          active_start: "07:30",
          active_end: "20:00",
        },
        {
          schedule_type: "weekend",
          active_start: "08:00",
          active_end: "21:00",
        },
      ],
      expect.anything(),
    );
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("puts the hours back and says why when they do not save", () => {
    vi.useFakeTimers();
    fail("setSchedules");
    renderControls();
    fireEvent.keyDown(weekdayStart(), { key: "PageUp" });
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "8:00 AM");
    act(() => vi.advanceTimersByTime(600));
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
    expect(screen.getByRole("alert")).toHaveTextContent(FAILED);
  });

  it("still saves a change when the screen is left before the delay ends", () => {
    vi.useFakeTimers();
    const { unmount } = renderControls();
    fireEvent.keyDown(weekdayStart(), { key: "ArrowRight" });
    unmount();
    expect(h.m.setSchedules).toHaveBeenCalledTimes(1);
    act(() => vi.advanceTimersByTime(600));
    expect(h.m.setSchedules).toHaveBeenCalledTimes(1);
  });

  it("asks before turning the hours off, then removes them", async () => {
    renderControls();
    await userEvent.click(hoursSwitch());
    expect(h.m.removeSchedules).not.toHaveBeenCalled();
    expect(dialog()).toHaveTextContent("Stop using these hours?");
    expect(dialog()).toHaveTextContent("The phone can ring at any hour");

    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Cancel" }),
    );
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "true");

    await userEvent.click(hoursSwitch());
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Turn off" }),
    );
    expect(h.m.removeSchedules).toHaveBeenCalledTimes(1);
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "false");
    expect(
      screen.getByText(/The phone rings at any hour\./),
    ).toBeInTheDocument();
    // The hours can still be set, ready for turning them on again.
    expect(weekdayStart()).toBeEnabled();
  });

  it("turns the hours back on with the hours last shown", async () => {
    load({
      schedules: [
        {
          schedule_type: "weekday",
          active_start: "09:15:00",
          active_end: "17:00:00",
        },
        {
          schedule_type: "weekend",
          active_start: "10:00:00",
          active_end: "18:00:00",
        },
      ],
    });
    renderControls();
    await userEvent.click(hoursSwitch());
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Turn off" }),
    );
    await userEvent.click(hoursSwitch());
    expect(h.m.setSchedules).toHaveBeenCalledWith(
      [
        {
          schedule_type: "weekday",
          active_start: "09:15",
          active_end: "17:00",
        },
        {
          schedule_type: "weekend",
          active_start: "10:00",
          active_end: "18:00",
        },
      ],
      expect.anything(),
    );
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "true");
  });

  it("shows the hours it will start with when none were saved, and saves what is shown when turned on", async () => {
    load({ schedules: [] });
    renderControls();
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "false");
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
    expect(
      screen.getByText(/Set the hours above, then turn this on to use them\./),
    ).toBeInTheDocument();
    expect(h.m.setSchedules).not.toHaveBeenCalled();

    await userEvent.click(hoursSwitch());
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "true");
    expect(h.m.setSchedules).toHaveBeenCalledWith(
      [
        {
          schedule_type: "weekday",
          active_start: "07:00",
          active_end: "20:00",
        },
        {
          schedule_type: "weekend",
          active_start: "08:00",
          active_end: "21:00",
        },
      ],
      expect.anything(),
    );
  });

  it("keeps the hours on and says why when turning them off fails", async () => {
    fail("removeSchedules");
    renderControls();
    await userEvent.click(hoursSwitch());
    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Turn off" }),
    );
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("alert")).toHaveTextContent(FAILED);
  });

  it("says when only one kind of day has hours saved", () => {
    load({
      schedules: [
        {
          schedule_type: "weekday",
          active_start: "07:00",
          active_end: "20:00",
        },
      ],
    });
    renderControls();
    expect(
      screen.getByText(/No weekend hours are saved yet/),
    ).toBeInTheDocument();
  });
});

describe("Controls: saying a change was saved", () => {
  it("fills a status that was already in the page, so it is read out", async () => {
    renderControls();
    const section = screen
      .getByRole("heading", { name: "Outside those hours" })
      .closest("section") as HTMLElement;
    const status = within(section).getByRole("status");
    expect(status).toBeEmptyDOMElement();

    await userEvent.click(screen.getByRole("radio", { name: /Busy signal/ }));
    expect(status).toHaveTextContent("Saved.");
    expect(within(section).getByRole("status")).toBe(status);
  });
});

describe("Controls: outside those hours", () => {
  it("offers voicemail or a busy signal, and saves the choice", async () => {
    renderControls();
    const group = screen.getByRole("radiogroup", {
      name: "What a caller hears after hours",
    });
    expect(within(group).getAllByRole("radio")).toHaveLength(2);
    expect(screen.getByRole("radio", { name: /Voicemail/ })).toBeChecked();

    await userEvent.click(screen.getByRole("radio", { name: /Busy signal/ }));
    expect(h.m.afterHours).toHaveBeenCalledWith("busy", expect.anything());
    expect(screen.getByRole("radio", { name: /Busy signal/ })).toBeChecked();
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("goes back to the saved choice and says why when it does not save", async () => {
    fail("afterHours");
    renderControls();
    await userEvent.click(screen.getByRole("radio", { name: /Busy signal/ }));
    expect(screen.getByRole("radio", { name: /Voicemail/ })).toBeChecked();
    expect(screen.getByRole("alert")).toHaveTextContent(FAILED);
  });
});

describe("Controls: other callers", () => {
  const callers = () =>
    screen.getByRole("switch", { name: "Let other callers through" });

  it("asks before letting all callers through", async () => {
    renderControls();
    await userEvent.click(callers());
    expect(h.m.allowAll).not.toHaveBeenCalled();
    expect(dialog()).toHaveTextContent("Let all callers through?");

    await userEvent.click(
      within(dialog()).getByRole("button", { name: "Let them through" }),
    );
    expect(h.m.allowAll).toHaveBeenCalledWith(true, expect.anything());
    expect(callers()).toHaveAttribute("aria-checked", "true");
  });

  it("goes back to the list only, without asking", async () => {
    load({ allow_all_callers: true });
    renderControls();
    await userEvent.click(callers());
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(h.m.allowAll).toHaveBeenCalledWith(false, expect.anything());
  });

  it("puts the switch back and says why when it does not save", async () => {
    fail("allowAll");
    load({ allow_all_callers: true });
    renderControls();
    await userEvent.click(callers());
    expect(callers()).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("alert")).toHaveTextContent(FAILED);
  });
});

describe("Controls: international calls", () => {
  const international = () =>
    screen.getByRole("switch", { name: "International calls" });

  it("is off while international calls are locked, and unlocks them when turned on", async () => {
    renderControls();
    expect(international()).toHaveAttribute("aria-checked", "false");
    expect(
      screen.getByText(/can't call numbers outside the US and Canada/),
    ).toBeInTheDocument();

    await userEvent.click(international());
    expect(h.m.lockIntl).toHaveBeenCalledWith(false, expect.anything());
    expect(international()).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("locks them again when turned off", async () => {
    load({ lock_international: false });
    renderControls();
    expect(international()).toHaveAttribute("aria-checked", "true");
    await userEvent.click(international());
    expect(h.m.lockIntl).toHaveBeenCalledWith(true, expect.anything());
  });

  it("puts the switch back and says why when it does not save", async () => {
    fail("lockIntl");
    renderControls();
    await userEvent.click(international());
    expect(international()).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("alert")).toHaveTextContent(FAILED);
  });
});
