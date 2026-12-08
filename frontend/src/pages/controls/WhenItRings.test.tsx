import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../../types/parental-controls";
import { ApiError } from "../../api/client";
import { WhenItRings } from "./WhenItRings";

type Options = {
  onSuccess?: () => void;
  onError?: (error?: unknown) => void;
};
type Request =
  | { kind: "put"; schedules: ScheduleInput[]; options: Options }
  | { kind: "delete"; options: Options };

const h = vi.hoisted(() => ({ requests: [] as unknown[] }));
const requests = () => h.requests as Request[];

vi.mock("../../hooks/usePhoneSchedule", async (original) => ({
  ...(await original<typeof import("../../hooks/usePhoneSchedule")>()),
  useSetSchedules: () => ({
    setSchedules: (schedules: ScheduleInput[], options: Options) =>
      h.requests.push({ kind: "put", schedules, options }),
  }),
  useRemoveSchedules: () => ({
    removeSchedules: (_: undefined, options: Options) =>
      h.requests.push({ kind: "delete", options }),
  }),
}));
vi.mock("../../hooks/useAllowedContacts", () => ({
  useSupportedTimezones: () => ({ data: [] }),
}));

const succeed = (index: number) =>
  act(() => requests()[index].options.onSuccess?.());
const fail = (index: number, error?: unknown) =>
  act(() => requests()[index].options.onError?.(error));
const SAVED: ScheduleResponse[] = [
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
];

const SAVED_INPUT_WEEKEND: ScheduleInput = {
  schedule_type: "weekend",
  active_start: "10:00",
  active_end: "18:00",
};

function hours(weekdayStart: string): ScheduleInput[] {
  return [
    {
      schedule_type: "weekday",
      active_start: weekdayStart,
      active_end: "17:00",
    },
    { schedule_type: "weekend", active_start: "10:00", active_end: "18:00" },
  ];
}

function ui(
  did: string,
  schedules: ScheduleResponse[],
  timezone = "America/Denver",
) {
  return (
    <MemoryRouter>
      <WhenItRings did={did} schedules={schedules} timezone={timezone} />
    </MemoryRouter>
  );
}

const slider = (name: string) => screen.getByRole("slider", { name });
const weekendEnd = () => slider("Weekends: phone stops ringing");

const weekdayStart = () =>
  screen.getByRole("slider", { name: "Weekdays: phone starts ringing" });
const hoursSwitch = () =>
  screen.getByRole("switch", { name: "Use these hours" });
const dialog = () => screen.getByRole("alertdialog");
/** One step of the slider is 15 minutes. */
const later = () => fireEvent.keyDown(weekdayStart(), { key: "ArrowRight" });
const wait = () => act(() => vi.advanceTimersByTime(600));

async function turnOff() {
  await userEvent.click(hoursSwitch());
  await userEvent.click(
    within(dialog()).getByRole("button", { name: "Turn off" }),
  );
}

beforeEach(() => {
  h.requests = [];
  window.localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("saving the hours, one request at a time", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  it("keeps the newer hours when an older save fails, and says Saved only for what the server holds", () => {
    render(ui("3035550101", SAVED));

    later(); // A: 9:30
    wait();
    expect(requests()).toHaveLength(1);

    later(); // B: 9:45, chosen while A is still on its way
    fail(0);
    // A's failure must not put the sliders back: B was chosen since.
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "9:45 AM");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    wait();
    expect(requests()).toHaveLength(2);
    expect(requests()[1]).toMatchObject({
      kind: "put",
      schedules: hours("09:45"),
    });
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();

    succeed(1);
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "9:45 AM");
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("never has two saves on their way at once", () => {
    render(ui("3035550102", SAVED));

    later();
    wait(); // A sent
    later();
    wait(); // B is due, but A has not answered
    later();
    wait(); // C replaces B in the queue
    expect(requests()).toHaveLength(1);

    succeed(0);
    // A is saved, but the screen shows C: not "Saved." yet.
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();
    expect(requests()).toHaveLength(2);
    expect(requests()[1]).toMatchObject({
      kind: "put",
      schedules: hours("10:00"),
    });

    succeed(1);
    expect(requests()).toHaveLength(2);
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("puts the hours back and says why when the latest save fails", () => {
    render(ui("3035550103", SAVED));
    later();
    wait();
    fail(0);
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "9:15 AM");
    expect(screen.getByRole("alert")).toHaveTextContent(
      /couldn't save that, so it's back to how it was/,
    );
  });

  it("turns off only after a save that is on its way has finished", () => {
    render(ui("3035550104", SAVED));
    later();
    wait(); // the save is on its way

    fireEvent.click(hoursSwitch());
    fireEvent.click(within(dialog()).getByRole("button", { name: "Turn off" }));
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "false");
    expect(requests()).toHaveLength(1);

    succeed(0);
    expect(requests()).toHaveLength(2);
    expect(requests()[1].kind).toBe("delete");
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();

    succeed(1);
    expect(screen.getByText("Saved.")).toBeInTheDocument();
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "false");
  });

  it("drops a change still waiting to be sent when the hours are turned off", () => {
    render(ui("3035550105", SAVED));
    later(); // not sent yet
    fireEvent.click(hoursSwitch());
    fireEvent.click(within(dialog()).getByRole("button", { name: "Turn off" }));
    wait();
    expect(requests().map((r) => r.kind)).toEqual(["delete"]);
  });
});

describe("leaving the screen in the middle of a save", () => {
  it("removes the hours only after the save on its way has finished", () => {
    vi.useFakeTimers();
    const { unmount } = render(ui("3035550106", SAVED));
    later();
    wait(); // the hours are on their way
    fireEvent.click(hoursSwitch());
    fireEvent.click(within(dialog()).getByRole("button", { name: "Turn off" }));

    unmount();
    // Two requests for one phone must not cross.
    expect(requests().map((r) => r.kind)).toEqual(["put"]);

    succeed(0);
    expect(requests().map((r) => r.kind)).toEqual(["put", "delete"]);
  });
});

describe("turning the hours off and on again", () => {
  it("brings back the last hours after a reload, without asking", async () => {
    const did = "3035550111";
    const first = render(ui(did, SAVED));
    await turnOff();
    expect(dialog).toThrow(); // closed
    succeed(0);
    first.unmount();

    // A reload: the server has no hours for this phone any more.
    h.requests = [];
    render(ui(did, []));
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "false");
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "9:15 AM");
    expect(
      screen.getByText(/Set the hours above, then turn this on to use them\./),
    ).toBeInTheDocument();

    await userEvent.click(hoursSwitch());
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(requests()).toHaveLength(1);
    expect(requests()[0]).toMatchObject({
      kind: "put",
      schedules: hours("09:15"),
    });
  });

  it("tells the truth in the dialog: the hours are kept on this device", async () => {
    render(ui("3035550112", SAVED));
    await userEvent.click(hoursSwitch());
    expect(dialog()).toHaveTextContent(
      "These hours are kept on this device, so you can turn them back on here.",
    );
  });

  it("keeps each phone's hours apart", async () => {
    const first = render(ui("3035550113", SAVED));
    await turnOff();
    first.unmount();

    render(ui("3035550114", []));
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
  });

  it("ignores stored hours it cannot read", () => {
    window.localStorage.setItem(
      "howdybox:ring-hours:3035550115",
      '{"weekday":{"start":900,"end":60}}',
    );
    render(ui("3035550115", []));
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
  });

  it("ignores stored hours past the end of the track, which no slider can show", () => {
    window.localStorage.setItem(
      "howdybox:ring-hours:3035550116",
      '{"weekday":{"start":600,"end":1440},"weekend":{"start":600,"end":1440}}',
    );
    render(ui("3035550116", []));
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
  });

  describe("when the browser cannot store anything", () => {
    beforeEach(() => {
      const refuse = () => {
        throw new DOMException("denied", "SecurityError");
      };
      vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
      vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    });

    it("says so in the dialog instead of promising the hours will be there", async () => {
      render(ui("3035550121", SAVED));
      await userEvent.click(hoursSwitch());
      expect(dialog()).toHaveTextContent(
        "This browser can't keep these hours. If you turn hours back on later, you may need to set them again.",
      );
      expect(dialog()).not.toHaveTextContent("kept on this device");
    });

    it("still turns off, and brings the hours back while the page stays open", async () => {
      render(ui("3035550122", SAVED));
      await turnOff();
      expect(requests()[0].kind).toBe("delete");
      succeed(0);

      await userEvent.click(hoursSwitch());
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
      expect(requests()[1]).toMatchObject({
        kind: "put",
        schedules: hours("09:15"),
      });
    });

    it("applies only the hours on the sliders when nothing is remembered", async () => {
      render(ui("3035550123", []));
      expect(weekendEnd()).toHaveAttribute("aria-valuetext", "9:00 PM");
      await userEvent.click(hoursSwitch());
      expect(requests()[0]).toMatchObject({
        kind: "put",
        schedules: [
          { schedule_type: "weekday", active_start: "07:00" },
          { schedule_type: "weekend", active_end: "21:00" },
        ],
      });
    });
  });

  it("finds the hours again after leaving the page when storage can be read but not written", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const did = "3035550124";
    const first = render(ui(did, SAVED));
    await turnOff();
    succeed(0);
    first.unmount();

    render(ui(did, []));
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "9:15 AM");
  });
});

describe("choosing hours before turning them on", () => {
  it("lets the hours be set while they are off, saving nothing until they are turned on", async () => {
    render(ui("3035550131", []));
    expect(weekdayStart()).toBeEnabled();

    later(); // 7:15, while off
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:15 AM");
    expect(requests()).toHaveLength(0);

    await userEvent.click(hoursSwitch());
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(requests()).toHaveLength(1);
    expect(requests()[0]).toMatchObject({
      kind: "put",
      schedules: [
        {
          schedule_type: "weekday",
          active_start: "07:15",
          active_end: "20:00",
        },
        {
          schedule_type: "weekend",
          active_start: "08:00",
          active_end: "21:00",
        },
      ],
    });
    succeed(0);
    expect(hoursSwitch()).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("offers the plain defaults whatever the timezone", () => {
    // Hours that cross midnight on the carrier's clock are fine now, so
    // nothing is moved in for a timezone west or east of US Eastern.
    render(ui("3035550132", [], "Pacific/Honolulu"));
    expect(weekendEnd()).toHaveAttribute("aria-valuetext", "9:00 PM");
    expect(weekdayStart()).toHaveAttribute("aria-valuetext", "7:00 AM");
  });

  it("says the general message when a save fails", async () => {
    render(ui("3035550136", []));
    await userEvent.click(hoursSwitch());
    fail(0, new ApiError(400, "Invalid schedule"));
    expect(screen.getByRole("alert")).toHaveTextContent(
      /couldn't save that, so it's back to how it was/,
    );
  });
});

describe("a kind of day with nothing saved", () => {
  const WEEKDAYS_ONLY: ScheduleResponse[] = [SAVED[0]];

  it("shows the default hours for it, and saves those", () => {
    vi.useFakeTimers();
    render(ui("3035550141", WEEKDAYS_ONLY, "America/Los_Angeles"));
    expect(weekendEnd()).toHaveAttribute("aria-valuetext", "9:00 PM");

    later();
    wait();
    expect(requests()[0]).toMatchObject({
      kind: "put",
      schedules: [
        {
          schedule_type: "weekday",
          active_start: "09:30",
          active_end: "17:00",
        },
        {
          schedule_type: "weekend",
          active_start: "08:00",
          active_end: "21:00",
        },
      ],
    });
  });
});

describe("hours that run overnight", () => {
  const NIGHTS: ScheduleResponse[] = [
    {
      schedule_type: "weekday",
      active_start: "19:00:00",
      active_end: "07:00:00",
    },
    SAVED[1],
  ];

  it("shows saved overnight hours and says when they end", () => {
    render(ui("3035550161", NIGHTS));
    expect(
      screen.getByText("7:00 PM – 7:00 AM the next morning"),
    ).toBeInTheDocument();
    expect(slider("Weekdays: phone stops ringing")).toHaveAttribute(
      "aria-valuetext",
      "7:00 AM the next morning",
    );
  });

  it("saves hours whose end is moved before their start, from the keyboard", () => {
    vi.useFakeTimers();
    const lateEvening: ScheduleResponse[] = [
      {
        schedule_type: "weekday",
        active_start: "19:00:00",
        active_end: "23:45:00",
      },
      SAVED[1],
    ];
    render(ui("3035550162", lateEvening, "America/Los_Angeles"));
    const weekdayEnd = slider("Weekdays: phone stops ringing");
    // The first Home stops next to the start; the second goes past it.
    fireEvent.keyDown(weekdayEnd, { key: "Home" });
    expect(weekdayEnd).toHaveAttribute("aria-valuetext", "7:15 PM");
    fireEvent.keyDown(weekdayEnd, { key: "Home" });
    expect(weekdayEnd).toHaveAttribute("aria-valuetext", "midnight");
    fireEvent.keyDown(weekdayEnd, { key: "PageUp" });
    expect(weekdayEnd).toHaveAttribute(
      "aria-valuetext",
      "1:00 AM the next morning",
    );
    wait();
    expect(requests()[0]).toMatchObject({
      kind: "put",
      schedules: [
        {
          schedule_type: "weekday",
          active_start: "19:00",
          active_end: "01:00",
        },
        SAVED_INPUT_WEEKEND,
      ],
    });
  });

  it("keeps overnight hours on this device when turned off", async () => {
    const did = "3035550163";
    const first = render(ui(did, NIGHTS));
    await turnOff();
    succeed(0);
    first.unmount();

    render(ui(did, []));
    expect(slider("Weekdays: phone stops ringing")).toHaveAttribute(
      "aria-valuetext",
      "7:00 AM the next morning",
    );
  });
});
