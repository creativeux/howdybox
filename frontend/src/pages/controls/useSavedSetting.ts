import { useState } from "react";

export type SaveState = "idle" | "saving" | "saved" | "failed";

/** A save function shaped like a mutation hook's `mutate`. */
export type Save<T> = (
  value: T,
  options: { onSuccess: () => void; onError: () => void },
) => void;

/**
 * A setting that saves as soon as it changes. Shows the new value at once,
 * and goes back to the saved value if the save fails.
 */
export function useSavedSetting<T>(savedValue: T, save: Save<T>) {
  const [chosen, setChosen] = useState<{ value: T } | null>(null);
  const [state, setState] = useState<SaveState>("idle");

  function change(next: T) {
    setChosen({ value: next });
    setState("saving");
    save(next, {
      onSuccess: () => setState("saved"),
      onError: () => {
        setChosen(null);
        setState("failed");
      },
    });
  }

  return { value: chosen ? chosen.value : savedValue, change, state };
}
