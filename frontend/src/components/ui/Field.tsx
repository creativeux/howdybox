import { useId, type InputHTMLAttributes, type ReactNode } from "react";
import { Icon } from "./Icon";

export interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  /** Guidance shown under the input. */
  help?: ReactNode;
  /** An error message; replaces `help` and marks the input invalid. */
  error?: string;
  /** Render the value in the monospace face (numbers, codes). */
  mono?: boolean;
}

/** A labelled text input with help or error text. */
export function Field({
  label,
  help,
  error,
  mono = false,
  id,
  className,
  ...input
}: FieldProps) {
  const generated = useId();
  const inputId = id ?? generated;
  const noteId = `${inputId}-note`;
  const note = error ?? help;
  return (
    <div className={error ? "hb-field hb-field-error" : "hb-field"}>
      <label htmlFor={inputId}>{label}</label>
      <input
        id={inputId}
        className={["hb-input", mono && "hb-mono", className]
          .filter(Boolean)
          .join(" ")}
        aria-invalid={error ? true : undefined}
        aria-describedby={note ? noteId : undefined}
        {...input}
      />
      {note && (
        <p
          id={noteId}
          className="hb-field-help"
          role={error ? "alert" : undefined}
        >
          {error && <Icon name="error" size={14} />}
          {note}
        </p>
      )}
    </div>
  );
}
