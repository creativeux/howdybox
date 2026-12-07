import {
  useEffect,
  useId,
  useRef,
  type ReactNode,
  type RefObject,
} from "react";
import { Button } from "./Button";
import { useOverlayKeys } from "./useOverlayKeys";

export interface ConfirmDialogProps {
  /** The question, naming what will happen: "Remove Dad?". */
  title: string;
  /** What will change. Usually a sentence and a short list. */
  children?: ReactNode;
  /** The verb for the action: "Remove". */
  confirmLabel: string;
  cancelLabel?: string;
  /** `danger` for removing or turning off something that protects a child. */
  tone?: "primary" | "danger";
  /** Disables both buttons while the action runs, and keeps the dialog open. */
  busy?: boolean;
  /**
   * Where focus goes on close when the element that opened the dialog is
   * gone (the "Remove" button of a row the action deleted). Point it at
   * something that outlives the action, such as the list's heading (give a
   * non-interactive element `tabIndex={-1}`) or its "Add" button.
   */
  returnFocusTo?: RefObject<HTMLElement | null>;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Everything in a dialog that Tab should reach, fields included. */
const FOCUSABLE = [
  "button:not([disabled])",
  "a[href]",
  'input:not([disabled]):not([type="hidden"])',
  "select:not([disabled])",
  "textarea:not([disabled])",
].join(", ");

/** Focuses the first candidate still on the page that takes focus. */
function focusFirst(candidates: (Element | null | undefined)[]): boolean {
  for (const candidate of candidates) {
    if (!(candidate instanceof HTMLElement) || !candidate.isConnected) continue;
    candidate.focus();
    if (document.activeElement === candidate) return true;
  }
  return false;
}

/**
 * Asks before a change that is hard to undo. Opens focused on Cancel, keeps
 * focus inside, and closes on Escape or a press outside, except while `busy`.
 *
 * On close, focus returns to where it was. If that element no longer exists
 * (the action removed it), focus goes to `returnFocusTo` when given, and
 * otherwise to the page's `<main>`, so it is never lost to the document body.
 */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  cancelLabel = "Cancel",
  tone = "primary",
  busy = false,
  returnFocusTo,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const titleId = useId();
  const bodyId = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const previous = document.activeElement;
    cancel.current?.focus();
    return () => {
      // Read at close on purpose: the fallback is whatever is there by then.
      // eslint-disable-next-line react-hooks/exhaustive-deps
      if (focusFirst([previous, returnFocusTo?.current])) return;
      const main = document.querySelector("main");
      if (main && !main.hasAttribute("tabindex")) main.tabIndex = -1;
      main?.focus();
    };
    // Focus is captured on open and restored on close, once each.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A button that becomes disabled drops focus; hold it on the dialog while
  // busy, and hand it back to Cancel if the dialog stays open afterwards.
  useEffect(() => {
    const active = document.activeElement;
    if (busy) dialog.current?.focus();
    else if (active === dialog.current || active === document.body)
      cancel.current?.focus();
  }, [busy]);

  // The keys work wherever focus has landed, and only while this dialog is
  // the overlay on top.
  useOverlayKeys(true, (e) => {
    const panel = dialog.current;
    if (!panel) return;
    if (e.key === "Escape") {
      if (!busy) onCancel();
      return;
    }
    if (e.key !== "Tab") return;
    const items = panel.querySelectorAll<HTMLElement>(FOCUSABLE);
    if (items.length === 0) {
      e.preventDefault();
      panel.focus();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    const inside = active !== panel && panel.contains(active);
    if (e.shiftKey && (!inside || active === first)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (!inside || active === last)) {
      e.preventDefault();
      first.focus();
    }
  });

  return (
    <div
      className="fa-dialog-layer"
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget) return;
        // Keeps focus in the dialog when the press does not close it.
        e.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <div
        ref={dialog}
        className="hb-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={children ? bodyId : undefined}
        tabIndex={-1}
      >
        <h3 id={titleId}>{title}</h3>
        {children && <div id={bodyId}>{children}</div>}
        <footer>
          <Button ref={cancel} onClick={onCancel} disabled={busy}>
            {cancelLabel}
          </Button>
          <Button variant={tone} onClick={onConfirm} disabled={busy}>
            {confirmLabel}
          </Button>
        </footer>
      </div>
    </div>
  );
}
