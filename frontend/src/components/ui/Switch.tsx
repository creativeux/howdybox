import { useId, type ReactNode } from "react";

export interface SwitchProps {
  label: string;
  /** What the current setting means, in a sentence. */
  description?: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}

/** A rocker switch with its label, description and state word. */
export function Switch({
  label,
  description,
  checked,
  onChange,
  disabled = false,
}: SwitchProps) {
  const descriptionId = useId();
  return (
    <div className="hb-switchrow">
      <div>
        <b>{label}</b>
        {description && (
          <div id={descriptionId} className="fa-small">
            {description}
          </div>
        )}
      </div>
      <span className="hb-switch-state" aria-hidden="true">
        {checked ? "On" : "Off"}
      </span>
      <button
        type="button"
        className="hb-switch"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        aria-describedby={description ? descriptionId : undefined}
        disabled={disabled}
        onClick={() => onChange(!checked)}
      />
    </div>
  );
}
