const HOLES: readonly (readonly [number, number])[] = [
  [75.2, 36.5],
  [65.8, 24.4],
  [51.6, 18.7],
  [36.5, 20.8],
  [24.4, 30.2],
  [18.7, 44.4],
  [20.8, 59.5],
  [30.2, 71.6],
  [44.4, 77.3],
  [59.5, 75.2],
];

/** The cherry rotary dial. Illustration colours, never used for state. */
function Dial({ size, label }: { size: number; label?: string }) {
  return (
    <svg
      viewBox="0 0 96 96"
      width={size}
      height={size}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <circle fill="var(--phone-cherry)" cx="48" cy="48" r="46" />
      {HOLES.map(([cx, cy]) => (
        <circle key={cx} fill="var(--phone-ivory)" cx={cx} cy={cy} r="6.2" />
      ))}
      <circle fill="var(--ink)" cx="48" cy="48" r="11" />
      <rect
        fill="var(--phone-ivory)"
        x="71.8"
        y="58.5"
        width="20"
        height="6.4"
        rx="3.2"
        transform="rotate(22 81.8 61.7)"
      />
    </svg>
  );
}

export interface LogoProps {
  /** `wordmark`: "HowdyBox" with the dial as the first o. `mark`: the dial. */
  variant?: "wordmark" | "mark";
  /** Height of the mark in pixels (ignored by the wordmark). */
  size?: number;
  className?: string;
}

export function Logo({
  variant = "wordmark",
  size = 28,
  className,
}: LogoProps) {
  if (variant === "mark") {
    return (
      <span className={className ? `fa-mark ${className}` : "fa-mark"}>
        <Dial size={size} label="HowdyBox" />
      </span>
    );
  }
  return (
    <span
      className={className ? `fa-wordmark ${className}` : "fa-wordmark"}
      role="img"
      aria-label="HowdyBox"
    >
      <span aria-hidden="true">H</span>
      <Dial size={17} />
      <span aria-hidden="true">wdyBox</span>
    </span>
  );
}
