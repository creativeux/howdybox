import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Switch } from "./Switch";

describe("Switch", () => {
  it("is a named switch that reports and flips its state", async () => {
    const onChange = vi.fn();
    render(
      <Switch
        label="International calls"
        description="The phone can't call outside the US and Canada."
        checked={false}
        onChange={onChange}
      />,
    );
    const control = screen.getByRole("switch", { name: "International calls" });
    expect(control).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText("Off")).toBeInTheDocument();
    await userEvent.click(control);
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("shows On and does not change while disabled", async () => {
    const onChange = vi.fn();
    render(
      <Switch label="Use these hours" checked onChange={onChange} disabled />,
    );
    expect(screen.getByText("On")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch"));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("is described by its description, when it has one", () => {
    const { rerender } = render(
      <Switch
        label="International calls"
        description="The phone can't call outside the US and Canada."
        checked={false}
        onChange={() => {}}
      />,
    );
    expect(screen.getByRole("switch")).toHaveAccessibleDescription(
      "The phone can't call outside the US and Canada.",
    );
    rerender(
      <Switch
        label="International calls"
        checked={false}
        onChange={() => {}}
      />,
    );
    expect(screen.getByRole("switch")).not.toHaveAttribute("aria-describedby");
  });
});
