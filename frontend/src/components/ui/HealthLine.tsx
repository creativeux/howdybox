import type { ReactNode } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons";

export type HealthTone = "success" | "info" | "warning" | "danger" | "external";

const TONE_ICON: Record<HealthTone, IconName> = {
  success: "check",
  info: "info",
  warning: "alert",
  danger: "error",
  external: "cloud-off",
};

export interface HealthLineProps {
  tone?: HealthTone;
  /** One sentence: whether the phone works. */
  title: string;
  /** What still works and what does not. Turns the line into a block. */
  detail?: ReactNode;
  /** The one action that leads to the fix. */
  action?: ReactNode;
}

/**
 * The answer to "does the phone work?". A calm single line when all is well;
 * a block with what still works and one action when it is not.
 */
export function HealthLine({
  tone = "success",
  title,
  detail,
  action,
}: HealthLineProps) {
  const isBlock = Boolean(detail || action);
  const className = [
    "hb-card hb-health",
    tone !== "success" && `hb-health-${tone}`,
    isBlock && "fa-problem",
  ]
    .filter(Boolean)
    .join(" ");
  const sentence = (
    <>
      <span className="hb-health-dot">
        <Icon name={TONE_ICON[tone]} />
      </span>
      <span>
        <b>{title}</b>
        {detail && <span className="hb-muted">{detail}</span>}
      </span>
    </>
  );
  return (
    <div className={className} role={tone === "danger" ? "alert" : "status"}>
      {isBlock ? <div>{sentence}</div> : sentence}
      {action}
    </div>
  );
}
