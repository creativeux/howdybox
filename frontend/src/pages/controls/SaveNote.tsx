import type { SaveState } from "./useSavedSetting";

/** "Saved." after a change is saved, or what went wrong when it was not. */
export function SaveNote({
  state,
  error,
}: {
  state: SaveState;
  /** What happened and what to do, in plain words. */
  error: string;
}) {
  if (state === "saved") return <b role="status">Saved.</b>;
  if (state === "failed") {
    return (
      <span role="alert" className="text-danger" style={{ display: "block" }}>
        {error}
      </span>
    );
  }
  return null;
}
