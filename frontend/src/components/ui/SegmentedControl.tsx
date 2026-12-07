import { useRef, type KeyboardEvent } from "react";

export interface Segment<T extends string> {
  value: T;
  label: string;
}

export interface SegmentedControlProps<T extends string> {
  /** Names what the segments choose between. */
  label: string;
  segments: readonly Segment<T>[];
  value: T;
  onChange: (value: T) => void;
}

/** A compact one-of-several filter (a radio group). */
export function SegmentedControl<T extends string>({
  label,
  segments,
  value,
  onChange,
}: SegmentedControlProps<T>) {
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
    const next = (index + step + segments.length) % segments.length;
    refs.current[next]?.focus();
    onChange(segments[next].value);
  }

  // With no match the first option stays reachable by keyboard.
  const chosen = segments.findIndex((segment) => segment.value === value);
  const tabbable = Math.max(chosen, 0);

  return (
    <div className="hb-tabs fa-seg" role="radiogroup" aria-label={label}>
      {segments.map((segment, index) => {
        const checked = segment.value === value;
        return (
          <button
            key={segment.value}
            ref={(el) => {
              refs.current[index] = el;
            }}
            type="button"
            className="hb-tab"
            role="radio"
            aria-checked={checked}
            tabIndex={index === tabbable ? 0 : -1}
            onClick={() => onChange(segment.value)}
            onKeyDown={(e) => onKeyDown(e, index)}
          >
            {segment.label}
          </button>
        );
      })}
    </div>
  );
}
