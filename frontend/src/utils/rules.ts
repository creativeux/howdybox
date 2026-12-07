import type { ControlsStatusResponse } from "../types/parental-controls";

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/**
 * What is known about a phone's rules. `none` is a phone whose controls were
 * never turned on (the server answers 404), which is different from `failed`:
 * a load that went wrong says nothing about the rules.
 */
export type RulesState = "loading" | "failed" | "none" | "loaded";

/** Reads a `useParentalControls` result. */
export function rulesState(query: {
  data?: ControlsStatusResponse;
  isLoading: boolean;
  isError: boolean;
  isNotConfigured: boolean;
}): RulesState {
  if (query.isNotConfigured) return "none";
  // Rules loaded earlier stay good when a later refresh fails.
  if (query.data) return "loaded";
  if (query.isError) return "failed";
  return query.isLoading ? "loading" : "none";
}

/**
 * Who can reach the phone, in a few words: "4 people, 2 always ring".
 * `undefined` means the phone has no controls; do not call this for rules
 * that failed to load (see `rulesState`).
 */
export function whoCanCall(controls: ControlsStatusResponse | undefined) {
  if (!controls?.enabled || controls.allow_all_callers) return "Anyone";
  const people = controls.contacts.length;
  if (people === 0) return "No one yet";
  const always = controls.contacts.filter((c) => c.emergency).length;
  const base = count(people, "person", "people");
  if (always === 0) return base;
  return `${base}, ${always} always ${always === 1 ? "rings" : "ring"}`;
}
