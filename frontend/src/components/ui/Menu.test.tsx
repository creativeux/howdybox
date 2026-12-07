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
    expect(trigger).toHaveFocus();
  });

  it("jumps to the first and last item with Home and End", async () => {
    const { trigger } = setup();
    await userEvent.click(trigger);
    await userEvent.keyboard("{End}");
    expect(screen.getByRole("menuitem", { name: "Second" })).toHaveFocus();
    await userEvent.keyboard("{Home}");
    expect(screen.getByRole("menuitem", { name: "First" })).toHaveFocus();
  });

  function setupWithHeader(onFollow = vi.fn()) {
    render(
      <Menu label="Account" triggerClassName="fa-avatarbtn" trigger="Open">
        {() => (
          <>
            <div>Sam Rivera</div>
            <a
              href="/settings"
              role="menuitem"
              onClick={(e) => {
                e.preventDefault();
                onFollow();
              }}
            >
              Settings
            </a>
            <button role="menuitem">Sign out</button>
          </>
        )}
      </Menu>,
    );
    return { onFollow, trigger: screen.getByRole("button", { name: "Open" }) };
  }

  it("still answers the keyboard after a press on text that is not an item", async () => {
    const { trigger } = setupWithHeader();
    await userEvent.click(trigger);
    await userEvent.click(screen.getByText("Sam Rivera"));
    expect(screen.getByRole("menu")).toBeInTheDocument();
    await userEvent.keyboard("{ArrowUp}");
    expect(screen.getByRole("menuitem", { name: "Sign out" })).toHaveFocus();
    await userEvent.click(screen.getByText("Sam Rivera"));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("closes on Escape even when focus has left for the page body", async () => {
    const { trigger } = setupWithHeader();
    await userEvent.click(trigger);
    (document.activeElement as HTMLElement).blur();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("acts on a focused link item with Space", async () => {
    const { onFollow, trigger } = setupWithHeader();
    await userEvent.click(trigger);
    expect(screen.getByRole("menuitem", { name: "Settings" })).toHaveFocus();
    await userEvent.keyboard(" ");
    expect(onFollow).toHaveBeenCalledTimes(1);
  });
});
