import { CheckLine } from "../../../components/ui/CheckLine";
import { List } from "../../../components/ui/ListRow";
import type { SnapshotProgress } from "../../../types/snapshot";
import { PHASES } from "./format";

/** A running diagnostic, step by step and in words. */
export function CaptureProgress({
  progress,
}: {
  progress: SnapshotProgress | null;
}) {
  if (!progress) {
    return (
      <p className="hb-muted" role="status">
        Connecting to the diagnostic service…
      </p>
    );
  }

  return (
    <div className="fa-stack" role="status">
      <p>
        <b>
          Running the diagnostic: step {progress.phase_number} of{" "}
          {progress.total_phases}.
        </b>{" "}
        <span className="hb-muted">{progress.message}</span>
      </p>
      <List>
        {PHASES.map(({ phase, label }, i) => {
          const step = i + 1;
          const isDone = step < progress.phase_number;
          const isActive = step === progress.phase_number;
          return (
            <CheckLine
              key={phase}
              tone={isDone ? "ok" : isActive ? "info" : "neutral"}
              title={label}
              detail={isDone ? "Done" : isActive ? "Checking now" : "Waiting"}
            />
          );
        })}
      </List>
    </div>
  );
}
