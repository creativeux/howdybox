import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export interface MenuProps {
  /** Names the menu for assistive technology: "Account". */
  label: string;
  /** Contents of the button that opens the menu. */
  trigger: ReactNode;
  /** Class of the trigger button (it carries the button's look). */
  triggerClassName: string;
  /** Accessible name of the trigger when its contents are not words. */
  triggerLabel?: string;
  /** `menu` for actions and links, `listbox` for choosing one of a set. */
  role?: "menu" | "listbox";
  /** Which edge of the trigger the menu lines up with. */
  align?: "start" | "end";
  /** Items; call `close` after acting on one. */
  children: (close: () => void) => ReactNode;
}

const ITEMS = "a[href], button:not([disabled])";

/**
 * A button that opens a list of actions or choices. Arrow keys, Home and End
 * move between items; Space or Enter acts on one. Escape, choosing an item or
 * pressing outside closes it and returns focus to the button.
 */
export function Menu({
  label,
  trigger,
  triggerClassName,
  triggerLabel,
  role = "menu",
  align = "end",
  children,
}: MenuProps) {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const buttonId = useId();
  const panelId = useId();

  useEffect(() => {
    if (open) panel.current?.querySelector<HTMLElement>(ITEMS)?.focus();
  }, [open]);

  function close() {
    setOpen(false);
    document.getElementById(buttonId)?.focus();
  }

  // Listens on the document so the keys work wherever focus has landed, such
  // as after a press on text in the menu that is not an item.
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.stopPropagation();
        setOpen(false);
        document.getElementById(buttonId)?.focus();
        return;
      }
      if (e.key === "Tab") {
        setOpen(false);
        return;
      }
      const items = Array.from(
        panel.current?.querySelectorAll<HTMLElement>(ITEMS) ?? [],
      );
      if (items.length === 0) return;
      const active = document.activeElement as HTMLElement;
      const index = items.indexOf(active);
      // A link does not act on Space by itself; a menu item must.
      if (e.key === " " && index >= 0 && active.tagName === "A") {
        e.preventDefault();
        active.click();
        return;
      }
      const last = items.length - 1;
      const next: Record<string, number> = {
        ArrowDown: index >= last ? 0 : index + 1,
        ArrowUp: index <= 0 ? last : index - 1,
        Home: 0,
        End: last,
      };
      if (!(e.key in next)) return;
      e.preventDefault();
      items[next[e.key]].focus();
    }
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [open, buttonId]);

  return (
    <div className="fa-menu-anchor">
      <button
        id={buttonId}
        type="button"
        className={triggerClassName}
        aria-label={triggerLabel}
        aria-haspopup={role}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((prev) => !prev)}
      >
        {trigger}
      </button>
      {open && (
        <>
          <div
            className="fa-scrim"
            data-testid="menu-scrim"
            onMouseDown={(e) => {
              // Without this the press itself would take focus off the button.
              e.preventDefault();
              close();
            }}
          />
          <div
            ref={panel}
            id={panelId}
            className={`fa-menu fa-menu-${align}`}
            role={role}
            aria-label={label}
            tabIndex={-1}
          >
            {children(close)}
          </div>
        </>
      )}
    </div>
  );
}
