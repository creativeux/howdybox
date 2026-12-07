import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Menu } from "./Menu";

function setup(onPick = vi.fn()) {
  render(
    <Menu label="Account" triggerClassName="fa-avatarbtn" trigger="Open">
      {(close) => (
        <>
          <button
            role="menuitem"
            onClick={() => {
              onPick("first");
              close();
            }}
          >
            First
          </button>
          <button role="menuitem">Second</button>
        </>
      )}
    </Menu>,
  );
  return { onPick, trigger: screen.getByRole("button", { name: "Open" }) };
}

describe("Menu", () => {
  it("is closed until the trigger is pressed, then focuses the first item", async () => {
    const { trigger } = setup();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("menu", { name: "Account" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "First" })).toHaveFocus();
  });

  it("moves between items with the arrow keys, wrapping", async () => {
    const { trigger } = setup();
    await userEvent.click(trigger);
    await userEvent.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Second" })).toHaveFocus();
    await userEvent.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "First" })).toHaveFocus();
    await userEvent.keyboard("{ArrowUp}");
    expect(screen.getByRole("menuitem", { name: "Second" })).toHaveFocus();
  });

  it("closes on Escape and returns focus to the trigger", async () => {
    const { trigger } = setup();
    await userEvent.click(trigger);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("closes when an item acts, and when pressing outside", async () => {
    const { onPick, trigger } = setup();
    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole("menuitem", { name: "First" }));
    expect(onPick).toHaveBeenCalledWith("first");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();

    await userEvent.click(trigger);
    await userEvent.click(screen.getByTestId("menu-scrim"));
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});
