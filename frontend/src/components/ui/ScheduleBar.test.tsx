import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { formatMinutes } from "./formatMinutes";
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

describe("formatMinutes", () => {
  it("formats 12-hour times", () => {
    expect(formatMinutes(0)).toBe("12:00 AM");
    expect(formatMinutes(7 * 60)).toBe("7:00 AM");
    expect(formatMinutes(12 * 60 + 15)).toBe("12:15 PM");
    expect(formatMinutes(23 * 60 + 45)).toBe("11:45 PM");
  });
});

describe("ScheduleBar", () => {
  it("shows the hours in words and exposes both ends as sliders", () => {
    const { startKnob, endKnob } = setup();
    expect(screen.getByText("7:00 AM – 8:00 PM")).toBeInTheDocument();
    expect(startKnob).toHaveAttribute("aria-valuetext", "7:00 AM");
    expect(startKnob).toHaveAttribute("aria-valuenow", "420");
    expect(endKnob).toHaveAttribute("aria-valuetext", "8:00 PM");
    expect(endKnob).toHaveAttribute("aria-valuemin", "435");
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

  it("never lets the ends meet or cross", async () => {
    const { onChange, startKnob, endKnob } = setup(600, 615);
    startKnob.focus();
    await userEvent.keyboard("{ArrowRight}");
    endKnob.focus();
    await userEvent.keyboard("{ArrowLeft}{Home}");
    expect(onChange).not.toHaveBeenCalled();
    startKnob.focus();
    await userEvent.keyboard("{End}");
    expect(onChange).not.toHaveBeenCalled();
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
});
