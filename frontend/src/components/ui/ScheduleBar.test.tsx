import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ScheduleBar } from "./ScheduleBar";

function setup(start = 7 * 60, end = 20 * 60) {
  const onChange = vi.fn();
  render(
    <ScheduleBar
      label="Weekdays"
      start={start}
      end={end}
      onChange={onChange}
    />,
  );
  return {
    onChange,
    startKnob: screen.getByRole("slider", {
      name: "Weekdays: phone starts ringing",
    }),
    endKnob: screen.getByRole("slider", {
      name: "Weekdays: phone stops ringing",
    }),
  };
}

/** Renders with the hours kept in state, as the pages do. */
function setupLive(start: number, end: number) {
  const onChange = vi.fn();
  function Live() {
    const [range, setRange] = useState({ start, end });
    return (
      <ScheduleBar
        label="Weekdays"
        start={range.start}
        end={range.end}
        onChange={(s, e) => {
          onChange(s, e);
          setRange({ start: s, end: e });
        }}
      />
    );
  }
  render(<Live />);
  return {
    onChange,
    startKnob: screen.getByRole("slider", {
      name: "Weekdays: phone starts ringing",
    }),
    endKnob: screen.getByRole("slider", {
      name: "Weekdays: phone stops ringing",
    }),
  };
}

describe("ScheduleBar", () => {
  it("shows the hours in words and exposes both ends as sliders", () => {
    const { startKnob, endKnob } = setup();
    expect(screen.getByText("7:00 AM – 8:00 PM")).toBeInTheDocument();
    expect(startKnob).toHaveAttribute("aria-valuetext", "7:00 AM");
    expect(startKnob).toHaveAttribute("aria-valuenow", "420");
    expect(endKnob).toHaveAttribute("aria-valuetext", "8:00 PM");
    // Either end can be anywhere in the day.
    expect(endKnob).toHaveAttribute("aria-valuemin", "0");
    expect(startKnob).toHaveAttribute("aria-valuemax", "1425");
  });

  it("describes hours that run overnight", () => {
    const { endKnob } = setup(19 * 60, 7 * 60);
    expect(
      screen.getByText("7:00 PM – 7:00 AM the next morning"),
    ).toBeInTheDocument();
    expect(endKnob).toHaveAttribute(
      "aria-valuetext",
      "7:00 AM the next morning",
    );
  });

  it("describes hours that end at midnight", () => {
    const { endKnob } = setup(19 * 60, 0);
    expect(screen.getByText("7:00 PM – midnight")).toBeInTheDocument();
    expect(endKnob).toHaveAttribute("aria-valuetext", "midnight");
  });

  it("moves in 15-minute steps with arrows and an hour with Page keys", async () => {
    const { onChange, startKnob, endKnob } = setup();
    startKnob.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(onChange).toHaveBeenLastCalledWith(435, 1200);
    await userEvent.keyboard("{PageDown}");
    expect(onChange).toHaveBeenLastCalledWith(360, 1200);
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenLastCalledWith(420, 1185);
    await userEvent.keyboard("{End}");
    expect(onChange).toHaveBeenLastCalledWith(420, 1425);
  });

  it("takes a second press to move the end past the start", async () => {
    const { onChange, endKnob } = setupLive(600, 615);
    endKnob.focus();
    // One stray press never turns 15 minutes into nearly a whole day.
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenLastCalledWith(600, 585);
    expect(endKnob).toHaveAttribute(
      "aria-valuetext",
      "9:45 AM the next morning",
    );
  });

  it("takes a second press to move the start past the end", async () => {
    const { onChange, startKnob } = setupLive(600, 615);
    startKnob.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.keyboard("{ArrowRight}");
    expect(onChange).toHaveBeenLastCalledWith(630, 615);
  });

  it("never crosses while a key is held down", async () => {
    // 10:00 AM to 11:00 AM; holding Left on the end shortens the hours.
    const { onChange, endKnob } = setupLive(600, 660);
    endKnob.focus();
    fireEvent.keyDown(endKnob, { key: "ArrowLeft" });
    for (let i = 0; i < 10; i++) {
      // The browser's auto-repeat while the key stays down.
      fireEvent.keyDown(endKnob, { key: "ArrowLeft", repeat: true });
    }
    expect(onChange).toHaveBeenLastCalledWith(600, 615);
    expect(endKnob).toHaveAttribute("aria-valuetext", "10:15 AM");
    // A fresh press crosses.
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenLastCalledWith(600, 585);
  });

  it("tells a screen reader that one more press goes past", async () => {
    const { endKnob } = setupLive(600, 615);
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Press again to make these hours run overnight.",
    );
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("forgets a stop once focus leaves the knob", async () => {
    const { onChange, startKnob, endKnob } = setupLive(600, 615);
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}");
    startKnob.focus();
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).not.toHaveBeenCalled();
  });

  it("stops a long jump next to the other end before crossing it", async () => {
    // 7:00 AM to 7:30 AM: Page Down on the end would land at 6:30 AM.
    const { onChange, endKnob } = setupLive(420, 450);
    endKnob.focus();
    await userEvent.keyboard("{PageDown}");
    expect(onChange).toHaveBeenLastCalledWith(420, 435);
    await userEvent.keyboard("{PageDown}");
    expect(onChange).toHaveBeenLastCalledWith(420, 375);
  });

  it("starts over after pressing the other way", async () => {
    const { onChange, endKnob } = setupLive(600, 615);
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}{ArrowRight}{ArrowLeft}");
    // Right went to 10:30 AM and Left back; the crossing has to start over.
    expect(onChange).toHaveBeenLastCalledWith(600, 615);
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenLastCalledWith(600, 615);
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenLastCalledWith(600, 585);
  });

  it("goes to the ends of the day with Home and End, stopping at the other end first", async () => {
    const { onChange, startKnob, endKnob } = setupLive(19 * 60, 7 * 60);
    startKnob.focus();
    await userEvent.keyboard("{Home}");
    expect(onChange).toHaveBeenLastCalledWith(435, 420);
    await userEvent.keyboard("{Home}");
    expect(onChange).toHaveBeenLastCalledWith(0, 420);
    await userEvent.keyboard("{End}");
    expect(onChange).toHaveBeenLastCalledWith(405, 420);
    await userEvent.keyboard("{End}");
    expect(onChange).toHaveBeenLastCalledWith(1425, 420);
    endKnob.focus();
    await userEvent.keyboard("{Home}");
    expect(onChange).toHaveBeenLastCalledWith(1425, 0);
  });

  it("never lets the ends meet", async () => {
    // The start at the last step of the day, the end at the first.
    const { onChange, startKnob, endKnob } = setup(1425, 0);
    startKnob.focus();
    await userEvent.keyboard("{ArrowRight}{End}");
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}{Home}");
    expect(onChange).not.toHaveBeenCalled();
  });

  it("steps Home past an end already at midnight", async () => {
    const { onChange, startKnob } = setup(60, 0);
    startKnob.focus();
    await userEvent.keyboard("{Home}");
    expect(onChange).toHaveBeenLastCalledWith(15, 0);
  });

  it("does not move while disabled", async () => {
    const onChange = vi.fn();
    render(
      <ScheduleBar
        label="Weekends"
        start={480}
        end={1260}
        onChange={onChange}
        disabled
      />,
    );
    for (const knob of screen.getAllByRole("slider")) {
      expect(knob).toBeDisabled();
    }
  });

  describe("dragging", () => {
    // A 288px track: one pixel is five minutes, a 15-minute step is 3px.
    const TRACK = { left: 0, top: 0, width: 288, height: 20 } as DOMRect;

    function Live({ start, end }: { start: number; end: number }) {
      const [range, setRange] = useState({ start, end });
      return (
        <ScheduleBar
          label="Weekdays"
          start={range.start}
          end={range.end}
          onChange={(s, e) => setRange({ start: s, end: e })}
        />
      );
    }

    function setupDrag(start: number, end: number) {
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(
        TRACK,
      );
      render(<Live start={start} end={end} />);
      const startKnob = screen.getByRole("slider", {
        name: "Weekdays: phone starts ringing",
      });
      const endKnob = screen.getByRole("slider", {
        name: "Weekdays: phone stops ringing",
      });
      const drag = (on: HTMLElement, from: number, ...to: number[]) => {
        fireEvent.pointerDown(on, { pointerId: 1, clientX: from });
        for (const clientX of to) {
          fireEvent.pointerMove(on, { pointerId: 1, clientX });
        }
        fireEvent.pointerUp(on, { pointerId: 1, clientX: to[to.length - 1] });
      };
      return { startKnob, endKnob, drag };
    }

    afterEach(() => vi.restoreAllMocks());

    it("moves the knob that was pressed when they are apart", () => {
      // 7:00 AM is at 84px, 8:00 PM at 240px.
      const { startKnob, endKnob, drag } = setupDrag(420, 1200);
      drag(startKnob, 84, 96);
      expect(startKnob).toHaveAttribute("aria-valuetext", "8:00 AM");
      expect(endKnob).toHaveAttribute("aria-valuetext", "8:00 PM");
      expect(startKnob).toHaveFocus();
      drag(endKnob, 240, 252);
      expect(endKnob).toHaveAttribute("aria-valuetext", "9:00 PM");
      expect(startKnob).toHaveAttribute("aria-valuetext", "8:00 AM");
    });

    it("stops moving once the pointer is released", () => {
      const { startKnob, drag } = setupDrag(420, 1200);
      drag(startKnob, 84, 96);
      fireEvent.pointerMove(startKnob, { pointerId: 1, clientX: 120 });
      expect(startKnob).toHaveAttribute("aria-valuetext", "8:00 AM");
    });

    it("drags the start back out from under the end when the knobs meet", () => {
      // 10:00 AM at 120px and 10:15 AM at 123px: the end knob is on top.
      const { startKnob, endKnob, drag } = setupDrag(600, 615);
      drag(endKnob, 124, 122, 108, 96);
      expect(startKnob).toHaveAttribute("aria-valuetext", "8:00 AM");
      expect(endKnob).toHaveAttribute("aria-valuetext", "10:15 AM");
      expect(startKnob).toHaveFocus();
    });

    it("drags the end away to the right when the knobs meet", () => {
      const { startKnob, endKnob, drag } = setupDrag(600, 615);
      drag(endKnob, 118, 132, 144);
      expect(startKnob).toHaveAttribute("aria-valuetext", "10:00 AM");
      expect(endKnob).toHaveAttribute("aria-valuetext", "12:00 PM");
    });

    it("can still move the start when both knobs sit at the latest time", () => {
      // 11:30 PM at 282px and 11:45 PM (the latest) at 285px.
      const { startKnob, endKnob, drag } = setupDrag(1410, 1425);
      drag(endKnob, 285, 270, 240);
      expect(startKnob).toHaveAttribute("aria-valuetext", "8:00 PM");
      expect(endKnob).toHaveAttribute("aria-valuetext", "11:45 PM");
    });

    it("picks by side when the knobs overlap but are more than a step apart", () => {
      // 10:00 AM at 120px and 11:00 AM at 132px: 12px apart, 28px wide.
      const { startKnob, endKnob, drag } = setupDrag(600, 660);
      drag(endKnob, 140, 150);
      expect(endKnob).toHaveAttribute("aria-valuetext", "12:30 PM");
      expect(startKnob).toHaveAttribute("aria-valuetext", "10:00 AM");
    });

    it("drags the end back past the start to run overnight", () => {
      // 7:00 AM at 84px, 8:00 PM at 240px; 5:00 AM is at 60px.
      const { startKnob, endKnob, drag } = setupDrag(420, 1200);
      drag(endKnob, 240, 200, 120, 60);
      expect(startKnob).toHaveAttribute("aria-valuetext", "7:00 AM");
      expect(endKnob).toHaveAttribute(
        "aria-valuetext",
        "5:00 AM the next morning",
      );
      expect(
        screen.getByText("7:00 AM – 5:00 AM the next morning"),
      ).toBeInTheDocument();
    });

    it("picks the knob on the left when overnight knobs overlap", () => {
      // Overnight 10:15 AM to 10:00 AM: the end is the left knob.
      const { startKnob, endKnob, drag } = setupDrag(615, 600);
      drag(endKnob, 121, 118, 96);
      expect(endKnob).toHaveAttribute(
        "aria-valuetext",
        "8:00 AM the next morning",
      );
      expect(startKnob).toHaveAttribute("aria-valuetext", "10:15 AM");
    });

    it("ignores a press while disabled", () => {
      const onChange = vi.fn();
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(
        TRACK,
      );
      render(
        <ScheduleBar
          label="Weekends"
          start={600}
          end={615}
          onChange={onChange}
          disabled
        />,
      );
      const knob = screen.getAllByRole("slider")[1];
      fireEvent.pointerDown(knob, { pointerId: 1, clientX: 122 });
      fireEvent.pointerMove(knob, { pointerId: 1, clientX: 60 });
      expect(onChange).not.toHaveBeenCalled();
    });
  });
});
