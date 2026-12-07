export interface StepperProps {
  /** Total number of steps. */
  total: number;
  /** The current step, counted from 1. */
  current: number;
  /** Name of the current step. */
  label: string;
  /** Name of the step after this one. */
  nextLabel?: string;
}

/** Progress through a fixed sequence, with the step named in words. */
export function Stepper({ total, current, label, nextLabel }: StepperProps) {
  return (
    <div className="hb-stepper" role="group" aria-label="Setup progress">
      <ol aria-hidden="true">
        {Array.from({ length: total }, (_, i) => (
          <li
            key={i}
            className={
              i + 1 < current ? "done" : i + 1 === current ? "now" : undefined
            }
          />
        ))}
      </ol>
      <p>
        <span className="hb-label">
          Step {current} of {total}
        </span>
        <b>{label}</b>
        {nextLabel && (
          <span className="fa-small" style={{ marginLeft: "auto" }}>
            Next: {nextLabel}
          </span>
        )}
      </p>
    </div>
  );
}
