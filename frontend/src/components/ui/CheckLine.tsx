import type { ReactNode } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons";

export type CheckTone = "ok" | "danger" | "warning" | "info" | "neutral";

const TONE_ICON: Record<CheckTone, IconName> = {
  ok: "check",
  danger: "error",
  warning: "alert",
  info: "info",
  neutral: "pending",
};

export interface CheckLineProps {
  tone?: CheckTone;
  /** The finding, as a sentence. */
  title: string;
  /** What it means for the phone. */
  detail?: ReactNode;
  /** What to try, and an action. */
  children?: ReactNode;
}

/** One result in a list of checks. Place inside a `List`. */
export function CheckLine({
  tone = "ok",
  title,
  detail,
  children,
}: CheckLineProps) {
  return (
    <div className={tone === "ok" ? "fa-check" : `fa-check fa-check-${tone}`}>
      <span className="hb-health-dot">
        <Icon name={TONE_ICON[tone]} size={16} />
      </span>
      <span className="fa-grow">
        <span>
          <b style={{ display: "block" }}>{title}</b>
          {detail && <span className="hb-muted">{detail}</span>}
        </span>
        {children}
      </span>
    </div>
  );
}

/** A "Try this" step inside a `CheckLine`. */
export function CheckStep({ children }: { children: ReactNode }) {
  return <div className="fa-step">{children}</div>;
}
