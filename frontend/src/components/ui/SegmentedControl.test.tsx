import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SegmentedControl } from "./SegmentedControl";

const SEGMENTS = [
  { value: "all", label: "All" },
  { value: "missed", label: "Missed" },
] as const;

describe("SegmentedControl", () => {
  it("shows which segment is chosen and changes on click and arrow key", async () => {
    const onChange = vi.fn();
    render(
      <SegmentedControl
        label="Show"
        segments={SEGMENTS}
        value="all"
        onChange={onChange}
      />,
    );
    expect(
      screen.getByRole("radiogroup", { name: "Show" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "All" })).toBeChecked();

    await userEvent.click(screen.getByRole("radio", { name: "Missed" }));
    expect(onChange).toHaveBeenLastCalledWith("missed");

    screen.getByRole("radio", { name: "All" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(onChange).toHaveBeenLastCalledWith("missed");
    expect(screen.getByRole("radio", { name: "Missed" })).toHaveFocus();
  });

  it("keeps exactly one segment in the tab order, the first if none is chosen", async () => {
    const { rerender } = render(
      <SegmentedControl
        label="Show"
        segments={SEGMENTS}
        value="missed"
        onChange={() => {}}
      />,
    );
    await userEvent.tab();
    expect(screen.getByRole("radio", { name: "Missed" })).toHaveFocus();

    (document.activeElement as HTMLElement).blur();
    rerender(
      <SegmentedControl
        label="Show"
        segments={SEGMENTS}
        value={"other" as "all"}
        onChange={() => {}}
      />,
    );
    await userEvent.tab();
    expect(screen.getByRole("radio", { name: "All" })).toHaveFocus();
    await userEvent.tab();
    expect(document.body).toHaveFocus();
  });
});
