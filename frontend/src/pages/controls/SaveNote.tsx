import type { SaveState } from "./useSavedSetting";

/**
 * "Saved." after a change is saved, or what went wrong when it was not.
 *
 * The status node is always in the page and only its text changes: a live
 * region that arrives already filled is often not read out. Render this
 * whatever the state, never behind a condition.
 */
export function SaveNote({
  state,
  error,
  block = false,
}: {
  state: SaveState;
  /** What happened and what to do, in plain words. */
  error: string;
  /** On a line of its own, which takes no room while there is nothing to say. */
  block?: boolean;
}) {
  const note = (
    <>
      <b role="status">{state === "saved" ? "Saved." : ""}</b>
      {state === "failed" && (
        <span role="alert" className="text-danger" style={{ display: "block" }}>
          {error}
        </span>
      )}
    </>
  );
  if (!block) return note;
  const quiet = state !== "saved" && state !== "failed";
  return <p className={quiet ? "sr-only" : "fa-small"}>{note}</p>;
}
