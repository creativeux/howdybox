import { useId, type ReactNode, type SelectHTMLAttributes } from "react";
import { Icon } from "../../components/ui";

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

/** Stands in for content that is still loading. */
export function StepSkeleton({
  label = "Loading",
  height = 160,
}: {
  label?: string;
  height?: number;
}) {
  return (
    <div
      role="status"
      aria-label={label}
      className="animate-pulse rounded-lg bg-surface-sunken"
      style={{ height }}
    />
  );
}
