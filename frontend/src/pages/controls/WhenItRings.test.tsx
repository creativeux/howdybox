import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../../types/parental-controls";
import { WhenItRings } from "./WhenItRings";

type Options = { onSuccess?: () => void; onError?: () => void };
type Request =
  | { kind: "put"; schedules: ScheduleInput[]; options: Options }
  | { kind: "delete"; options: Options };

const h = vi.hoisted(() => ({ requests: [] as unknown[] }));
const requests = () => h.requests as Request[];

vi.mock("../../hooks/usePhoneSchedule", () => ({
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
const fail = (index: number) =>
  act(() => requests()[index].options.onError?.());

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

function ui(did: string, schedules: ScheduleResponse[]) {
  return (
    <MemoryRouter>
      <WhenItRings did={did} schedules={schedules} timezone="America/Denver" />
    </MemoryRouter>
  );
}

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
      screen.getByText(/Turn this on to use the hours above again\./),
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
    await userEvent.click(hoursSwitch());
    expect(dialog()).toHaveTextContent("Start with these hours?");
  });

  it("ignores stored hours it cannot read", async () => {
    window.localStorage.setItem(
      "howdybox:ring-hours:3035550115",
      '{"weekday":{"start":900,"end":60}}',
    );
    render(ui("3035550115", []));
    await userEvent.click(hoursSwitch());
    expect(dialog()).toHaveTextContent("Weekdays, 7:00 AM to 8:00 PM.");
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

    it("asks before applying the starting hours when nothing is remembered", async () => {
      render(ui("3035550123", []));
      await userEvent.click(hoursSwitch());
      expect(requests()).toHaveLength(0);
      expect(dialog()).toHaveTextContent("Weekends, 8:00 AM to 9:00 PM.");
    });
  });
});
