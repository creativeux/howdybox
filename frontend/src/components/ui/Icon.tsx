import { ICON_PATHS, type IconName } from "./icons";

export interface IconProps {
  name: IconName;
  /** Pixel size; the design system uses 14, 16, 20, 24 and 28. */
  size?: number;
  className?: string;
}

/** A decorative line icon. Meaning is always carried by adjacent text. */
export function Icon({ name, size = 20, className }: IconProps) {
  const { circles, paths } = ICON_PATHS[name];
  return (
    <svg
      className={className ? `hb-icon ${className}` : "hb-icon"}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      data-icon={name}
    >
      {circles.map(([cx, cy, r]) => (
        <circle key={`${cx}-${cy}-${r}`} cx={cx} cy={cy} r={r} />
      ))}
      {paths.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
