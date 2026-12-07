import type { ControlsStatusResponse } from "../types/parental-controls";

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Who can reach the phone, in a few words: "4 people, 2 always ring". */
export function whoCanCall(controls: ControlsStatusResponse | undefined) {
  if (!controls?.enabled || controls.allow_all_callers) return "Anyone";
  const people = controls.contacts.length;
  if (people === 0) return "No one yet";
  const always = controls.contacts.filter((c) => c.emergency).length;
  const base = count(people, "person", "people");
  if (always === 0) return base;
  return `${base}, ${always} always ${always === 1 ? "rings" : "ring"}`;
}
