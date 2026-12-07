import type { ReactNode } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons";

export type NoticeTone = "info" | "success" | "warning" | "danger" | "external";

const TONE_ICON: Record<NoticeTone, IconName> = {
  info: "info",
  success: "check",
  warning: "alert",
  danger: "error",
  external: "cloud-off",
};

export interface NoticeProps {
  tone?: NoticeTone;
  title?: string;
  children?: ReactNode;
  /** A single action, shown at the end of the notice. */
  action?: ReactNode;
}

/** An inline message about the content next to it. */
export function Notice({
  tone = "info",
  title,
  children,
  action,
}: NoticeProps) {
  return (
    <div
      className={tone === "info" ? "hb-notice" : `hb-notice hb-notice-${tone}`}
      role={tone === "danger" ? "alert" : "status"}
    >
      <Icon name={TONE_ICON[tone]} />
      <div className="hb-grow">
        {title && <b>{title}</b>}
        {children}
      </div>
      {action}
    </div>
  );
}
