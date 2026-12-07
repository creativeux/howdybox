import { useEffect, useRef } from "react";

type KeyHandler = (e: KeyboardEvent) => void;

/** Open overlays, oldest first. Only the last one is given the keyboard. */
const open: { current: KeyHandler }[] = [];

function dispatch(e: KeyboardEvent) {
  const top = open[open.length - 1];
  if (!top) return;
  top.current(e);
  // Escape belongs to the top overlay alone: not to one underneath it, nor
  // to any other listener on the document.
  if (e.key === "Escape") e.stopImmediatePropagation();
}

/**
 * Gives an overlay (a dialog, a menu) the keyboard while it is the one on
 * top. It listens on the document, so the keys work wherever focus has
 * landed, and when one overlay opens over another only the newest hears
 * them: Escape closes the dialog and leaves the menu under it open.
 *
 * An overlay keeps its place from when it opened (`active` turning true)
 * until it closes, however often it renders in between.
 */
export function useOverlayKeys(active: boolean, onKeyDown: KeyHandler) {
  const handler = useRef(onKeyDown);
  useEffect(() => {
    handler.current = onKeyDown;
  });
  useEffect(() => {
    if (!active) return;
    if (open.length === 0) {
      document.addEventListener("keydown", dispatch, true);
    }
    open.push(handler);
    return () => {
      open.splice(open.indexOf(handler), 1);
      if (open.length === 0) {
        document.removeEventListener("keydown", dispatch, true);
      }
    };
  }, [active]);
}
