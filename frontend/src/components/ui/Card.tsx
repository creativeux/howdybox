import type { HTMLAttributes } from "react";

/** A raised surface that groups related content. */
export function Card({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={className ? `hb-card ${className}` : "hb-card"} {...rest} />
  );
}

/** The small uppercase label above a group of cards. */
export function SectionLabel({
  className,
  ...rest
}: HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={["hb-label fa-sec", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
