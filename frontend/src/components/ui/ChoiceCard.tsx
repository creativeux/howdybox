import { useRef, type KeyboardEvent, type ReactNode } from "react";

export interface Choice<T extends string> {
  value: T;
  title: string;
  description?: ReactNode;
}

export interface ChoiceGroupProps<T extends string> {
  /** Names the question for assistive technology. */
  label: string;
  choices: readonly Choice<T>[];
  value: T;
  onChange: (value: T) => void;
  disabled?: boolean;
}

/** One-of-several choice shown as cards (a radio group). */
export function ChoiceGroup<T extends string>({
  label,
  choices,
  value,
  onChange,
  disabled = false,
}: ChoiceGroupProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(e: KeyboardEvent, index: number) {
    const step =
      e.key === "ArrowRight" || e.key === "ArrowDown"
        ? 1
        : e.key === "ArrowLeft" || e.key === "ArrowUp"
          ? -1
          : 0;
    if (step === 0) return;
    e.preventDefault();
    const next = (index + step + choices.length) % choices.length;
    refs.current[next]?.focus();
    onChange(choices[next].value);
  }

  // With no match the first option stays reachable by keyboard.
  const chosen = choices.findIndex((choice) => choice.value === value);
  const tabbable = Math.max(chosen, 0);

  return (
    <div className="hb-choices" role="radiogroup" aria-label={label}>
      {choices.map((choice, index) => {
        const checked = choice.value === value;
        return (
          <button
            key={choice.value}
            ref={(el) => {
              refs.current[index] = el;
            }}
            type="button"
            className="hb-choice"
            role="radio"
            aria-checked={checked}
            tabIndex={index === tabbable ? 0 : -1}
            disabled={disabled}
            onClick={() => onChange(choice.value)}
            onKeyDown={(e) => onKeyDown(e, index)}
          >
            <i aria-hidden="true" />
            <span>
              <b>{choice.title}</b>
              {choice.description && <span>{choice.description}</span>}
            </span>
          </button>
        );
      })}
    </div>
  );
}
