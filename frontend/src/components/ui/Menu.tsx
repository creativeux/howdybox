import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";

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
 * A button that opens a list of actions or choices. Arrow keys move between
 * items; Escape, choosing an item or pressing outside closes it and returns
 * focus to the button.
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

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "Escape") {
      e.stopPropagation();
      close();
      return;
    }
    if (e.key === "Tab") {
      setOpen(false);
      return;
    }
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step === 0) return;
    e.preventDefault();
    const items = Array.from(
      panel.current?.querySelectorAll<HTMLElement>(ITEMS) ?? [],
    );
    if (items.length === 0) return;
    const index = items.indexOf(document.activeElement as HTMLElement);
    items[(index + step + items.length) % items.length].focus();
  }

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
            onMouseDown={() => setOpen(false)}
          />
          <div
            ref={panel}
            id={panelId}
            className={`fa-menu fa-menu-${align}`}
            role={role}
            aria-label={label}
            onKeyDown={onKeyDown}
          >
            {children(close)}
          </div>
        </>
      )}
    </div>
  );
}
