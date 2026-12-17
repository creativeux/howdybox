import { useId, type ReactNode, type SelectHTMLAttributes } from "react";
import { Icon } from "../../components/ui";
import { useSlow } from "../../hooks/useSlow";

export interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  /** Guidance shown under the select. */
  help?: ReactNode;
}

/** A labelled select, laid out like `Field`. */
export function SelectField({
  label,
  help,
  id,
  children,
  ...select
}: SelectFieldProps) {
  const generated = useId();
  const selectId = id ?? generated;
  const helpId = `${selectId}-note`;
  return (
    <div className="hb-field">
      <label htmlFor={selectId}>{label}</label>
      <select
        id={selectId}
        className="hb-input"
        aria-describedby={help ? helpId : undefined}
        {...select}
      >
        {children}
      </select>
      {help && (
        <p id={helpId} className="hb-field-help">
          {help}
        </p>
      )}
    </div>
  );
}

/** A quiet, centred way back, placed under a step's main button. */
export function BackButton({
  onClick,
  children,
}: {
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      className="fa-back"
      style={{
        alignSelf: "center",
        padding: 0,
        border: 0,
        background: "transparent",
        font: "inherit",
        fontWeight: 600,
        cursor: "pointer",
      }}
      onClick={onClick}
    >
      <Icon name="chevron-right" size={16} />
      {children}
    </button>
  );
}

/**
 * Stands in for content that is still loading: a spinner, what is loading
 * and, after a while, that it is slow (`slowNote`).
 */
export function StepSkeleton({
  label = "Loading",
  height = 160,
  slowNote = "This is taking longer than usual.",
}: {
  label?: string;
  height?: number;
  slowNote?: string;
}) {
  const slow = useSlow();
  return (
    <div
      role="status"
      className="hb-card"
      style={{
        minHeight: height,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        gap: "var(--space-3)",
        textAlign: "center",
      }}
    >
      <span
        aria-hidden="true"
        className="h-8 w-8 animate-spin rounded-full border-2 border-border border-t-primary"
      />
      <span>{label}…</span>
      {slow && <span className="fa-small">{slowNote}</span>}
    </div>
  );
}
