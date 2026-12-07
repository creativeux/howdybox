import type { ReactNode } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons";

export type StatusTone =
  | "neutral"
  | "info"
  | "success"
  | "warning"
  | "danger"
  | "external"
  | "strong"
  | "ended";

const TONE_ICON: Record<StatusTone, IconName> = {
  neutral: "pending",
  info: "info",
  success: "check",
  warning: "alert",
  danger: "error",
  external: "cloud-off",
  strong: "emergency",
  ended: "ended",
};

export interface StatusBadgeProps {
  tone?: StatusTone;
  /** Override the tone's icon (for example `progress` or `hold`). */
  icon?: IconName;
  /** The status word. A badge is never colour alone. */
  children: ReactNode;
}

export function StatusBadge({
  tone = "neutral",
  icon,
  children,
}: StatusBadgeProps) {
  return (
    <span
      className={tone === "neutral" ? "hb-badge" : `hb-badge hb-badge-${tone}`}
    >
      <Icon name={icon ?? TONE_ICON[tone]} size={14} />
      {children}
    </span>
  );
}
