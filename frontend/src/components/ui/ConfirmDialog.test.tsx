import { render, screen } from "@testing-library/react";
import { useRef, useState } from "react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";
import { Menu } from "./Menu";

function setup(busy = false) {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(
    <ConfirmDialog
      title="Remove Dad as an emergency contact?"
      confirmLabel="Remove"
      tone="danger"
      busy={busy}
      onConfirm={onConfirm}
      onCancel={onCancel}
    >
      <p>What will change:</p>
    </ConfirmDialog>,
  );
  return { onConfirm, onCancel };
}

describe("ConfirmDialog", () => {
  it("is a named alert dialog that opens focused on Cancel", () => {
    setup();
    expect(
      screen.getByRole("alertdialog", {
        name: "Remove Dad as an emergency contact?",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("What will change:")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Remove" })).toHaveClass(
      "hb-btn-danger",
    );
  });

  it("confirms, cancels, and cancels on Escape", async () => {
    const { onConfirm, onCancel } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    await userEvent.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(2);
  });

  it("keeps focus inside the dialog", async () => {
    setup();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Remove" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(screen.getByRole("button", { name: "Remove" })).toHaveFocus();
  });

  it("disables both buttons while the action runs", () => {
    setup(true);
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove" })).toBeDisabled();
  });

  it("returns focus to where it was when it closes", () => {
    const { unmount } = render(<button>Open</button>);
    const opener = screen.getByRole("button", { name: "Open" });
    opener.focus();
    const dialog = render(
      <ConfirmDialog
        title="Sure?"
        confirmLabel="Yes"
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    dialog.unmount();
    expect(opener).toHaveFocus();
    unmount();
  });

  it("describes itself with its body text", () => {
    setup();
    expect(screen.getByRole("alertdialog")).toHaveAccessibleDescription(
      "What will change:",
    );
  });

  it("closes on a press outside", async () => {
    const { onCancel } = setup();
    await userEvent.click(screen.getByRole("alertdialog").parentElement!);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("stays open and keeps focus inside while the action runs", async () => {
    const { onCancel } = setup(true);
    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(dialog.parentElement!);
    expect(onCancel).not.toHaveBeenCalled();
    await userEvent.tab();
    expect(dialog).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(dialog).toHaveFocus();
  });

  it("still closes on Escape and traps Tab after a press on its text", async () => {
    const { onCancel } = setup();
    await userEvent.click(screen.getByText("What will change:"));
    expect(screen.getByRole("button", { name: "Cancel" })).not.toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    await userEvent.click(screen.getByText("What will change:"));
    await userEvent.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("closes on Escape even when focus has left for the page body", async () => {
    const { onCancel } = setup();
    (document.activeElement as HTMLElement).blur();
    expect(document.body).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("reaches a field inside the dialog with Tab", async () => {
    render(
      <ConfirmDialog
        title="Rename the phone?"
        confirmLabel="Rename"
        onConfirm={vi.fn()}
        onCancel={vi.fn()}
      >
        <label>
          New name
          <input type="text" />
        </label>
        <label>
          Room
          <select>
            <option>Kitchen</option>
          </select>
        </label>
        <label>
          Note
          <textarea />
        </label>
      </ConfirmDialog>,
    );
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    // Shift+Tab from the first button wraps to the last item, not past the
    // fields; Tab from the last button wraps to the first field.
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Rename" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByLabelText("New name")).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByLabelText("Room")).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByLabelText("Note")).toHaveFocus();
    await userEvent.tab({ shift: true });
    await userEvent.tab({ shift: true });
    expect(screen.getByLabelText("New name")).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(screen.getByRole("button", { name: "Rename" })).toHaveFocus();
  });

  describe("over an open menu", () => {
    function MenuWithDialog() {
      const [asking, setAsking] = useState(false);
      // Rendered again on every key, as a real screen may be.
      const [, setKeys] = useState(0);
      return (
        <div onKeyDown={() => setKeys((n) => n + 1)}>
          <Menu label="Account" triggerClassName="fa-avatarbtn" trigger="Open">
            {() => (
              <button role="menuitem" onClick={() => setAsking(true)}>
                Sign out everywhere
              </button>
            )}
          </Menu>
          {asking && (
            <ConfirmDialog
              title="Sign out everywhere?"
              confirmLabel="Sign out"
              onConfirm={() => setAsking(false)}
              onCancel={() => setAsking(false)}
            />
          )}
        </div>
      );
    }

    it("closes only the dialog on Escape, then the menu on the next", async () => {
      render(<MenuWithDialog />);
      await userEvent.click(screen.getByRole("button", { name: "Open" }));
      await userEvent.click(
        screen.getByRole("menuitem", { name: "Sign out everywhere" }),
      );
      expect(screen.getByRole("alertdialog")).toBeInTheDocument();

      await userEvent.keyboard("{Escape}");
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
      expect(screen.getByRole("menu")).toBeInTheDocument();

      await userEvent.keyboard("{Escape}");
      expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    });

    it("keeps Tab in the dialog without closing the menu under it", async () => {
      render(<MenuWithDialog />);
      await userEvent.click(screen.getByRole("button", { name: "Open" }));
      await userEvent.click(
        screen.getByRole("menuitem", { name: "Sign out everywhere" }),
      );
      await userEvent.tab();
      expect(screen.getByRole("button", { name: "Sign out" })).toHaveFocus();
      await userEvent.tab();
      expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
      expect(screen.getByRole("menu")).toBeInTheDocument();
    });
  });

  function Row({ fallback }: { fallback: boolean }) {
    const [removed, setRemoved] = useState(false);
    const [asking, setAsking] = useState(false);
    const heading = useRef<HTMLHeadingElement>(null);
    return (
      <main>
        <h2 ref={heading} tabIndex={-1}>
          Contacts
        </h2>
        {!removed && (
          <button onClick={() => setAsking(true)}>Remove Dad</button>
        )}
        {asking && (
          <ConfirmDialog
            title="Remove Dad?"
            confirmLabel="Remove"
            returnFocusTo={fallback ? heading : undefined}
            onConfirm={() => {
              setRemoved(true);
              setAsking(false);
            }}
            onCancel={() => setAsking(false)}
          />
        )}
      </main>
    );
  }

  it("moves focus to returnFocusTo when the opener is gone", async () => {
    render(<Row fallback />);
    await userEvent.click(screen.getByRole("button", { name: "Remove Dad" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Contacts" })).toHaveFocus();
  });

  it("falls back to the main region when the opener is gone", async () => {
    render(<Row fallback={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Remove Dad" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(screen.getByRole("main")).toHaveFocus();
  });

  it("returns focus to the opener when it is still there", async () => {
    render(<Row fallback />);
    const opener = screen.getByRole("button", { name: "Remove Dad" });
    await userEvent.click(opener);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(opener).toHaveFocus();
  });
});
