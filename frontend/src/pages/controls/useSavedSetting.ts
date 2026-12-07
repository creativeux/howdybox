import { useCallback, useEffect, useRef, useState } from "react";

export type SaveState = "idle" | "saving" | "saved" | "failed";

/** A save function shaped like a mutation hook's `mutate`. */
export type Save<T> = (
  value: T,
  options: { onSuccess: () => void; onError: (error?: unknown) => void },
) => void;

interface Chosen<T> {
  value: T;
  /**
   * Set once the save has succeeded: the server value seen at that moment.
   * The chosen value is let go as soon as the server reports anything else.
   */
  settled?: { base: T };
}

/**
 * Sends the latest chosen value to the server, one write at a time.
 *
 * - A value chosen while a write is in flight waits for it, and only the
 *   latest waits: the last choice wins on the server as it does on screen.
 * - A write that fails after something newer was chosen does not undo the
 *   newer choice. Only the failure of the latest choice goes back to the
 *   server's value.
 * - `state` is "saved" only when the latest choice is what the server holds.
 * - Once a save has settled the server's value is followed again, so a
 *   change made elsewhere shows up when it is refetched.
 *
 * `write(value, delayMs)` can hold a value back for a moment (a slider being
 * dragged); a later `write` replaces it, and whatever was waiting behind the
 * write in flight. Whatever has not been sent when the screen is left is
 * still sent: at once if nothing is in flight, otherwise when that settles.
 * For that, `save` must report the result even after the screen has gone
 * (see `useSettledMutate`).
 *
 * `error` is what the failed save of the latest choice was rejected with.
 */
export function useLatestWrite<T>(
  saved: T,
  save: Save<T>,
  same: (a: T, b: T) => boolean = Object.is,
) {
  const [chosen, setChosen] = useState<Chosen<T> | null>(null);
  const [state, setState] = useState<SaveState>("idle");
  const [error, setError] = useState<unknown>(null);

  // The server has moved on from what it held when the save settled (or
  // caught up with it): follow the server again.
  if (
    chosen?.settled &&
    (same(saved, chosen.value) || !same(saved, chosen.settled.base))
  ) {
    setChosen(null);
  }

  const latest = useRef({ saved, save, same });
  useEffect(() => {
    latest.current = { saved, save, same };
  });

  /** The write in flight, and the value waiting behind it. */
  const flight = useRef<{ queued: { value: T } | null } | null>(null);
  /** A value held back for a moment before it is sent. */
  const held = useRef<{
    value: T;
    timer: ReturnType<typeof setTimeout>;
  } | null>(null);

  // `start` runs the next write when one settles; it reaches itself through
  // this ref.
  const next = useRef<(value: T) => void>(() => {});
  const start = useCallback((value: T) => {
    function settle(ok: boolean, failure?: unknown) {
      const queued = flight.current?.queued ?? null;
      flight.current = null;
      if (queued && !(ok && latest.current.same(queued.value, value))) {
        next.current(queued.value);
        return;
      }
      // Something newer is about to be sent: nothing to report yet.
      if (held.current) return;
      if (ok) {
        setChosen({ value, settled: { base: latest.current.saved } });
        setState("saved");
      } else {
        setChosen(null);
        setError(failure ?? null);
        setState("failed");
      }
    }
    flight.current = { queued: null };
    latest.current.save(value, {
      onSuccess: () => settle(true),
      onError: (failure) => settle(false, failure),
    });
  }, []);

  useEffect(() => {
    next.current = start;
  }, [start]);

  const submit = useCallback(
    (value: T) => {
      if (flight.current) flight.current.queued = { value };
      else start(value);
    },
    [start],
  );

  const write = useCallback(
    (next: T, delayMs = 0) => {
      setChosen({ value: next });
      setState("saving");
      if (held.current) clearTimeout(held.current.timer);
      held.current = null;
      // This choice replaces whatever was waiting behind the write in flight.
      if (flight.current) flight.current.queued = null;
      if (delayMs <= 0) {
        submit(next);
        return;
      }
      held.current = {
        value: next,
        timer: setTimeout(() => {
          held.current = null;
          submit(next);
        }, delayMs),
      };
    },
    [submit],
  );

  // Leaving the screen still sends the last choice, but never alongside a
  // write that is still in flight: it waits its turn behind that one.
  useEffect(
    () => () => {
      if (!held.current) return;
      clearTimeout(held.current.timer);
      const unsent = { value: held.current.value };
      held.current = null;
      if (flight.current) flight.current.queued = unsent;
      else next.current(unsent.value);
    },
    [],
  );

  return { value: chosen ? chosen.value : saved, state, error, write };
}

/**
 * A setting that saves as soon as it changes. Shows the new value at once,
 * goes back to the saved value if the save fails, and follows the saved
 * value again once the save has settled.
 */
export function useSavedSetting<T>(savedValue: T, save: Save<T>) {
  const { value, state, write } = useLatestWrite(savedValue, save);
  const change = useCallback((next: T) => write(next), [write]);
  return { value, change, state };
}
