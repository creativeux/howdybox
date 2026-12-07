import type { ReactNode } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons";

export interface EmptyStateProps {
  icon: IconName;
  title: string;
  /** What will appear here, or what to do next. */
  children?: ReactNode;
  action?: ReactNode;
}

/** Shown in place of a list or screen that has nothing in it yet. */
export function EmptyState({ icon, title, children, action }: EmptyStateProps) {
  return (
    <div className="hb-card hb-empty">
      <span className="hb-dir">
        <Icon name={icon} size={28} />
      </span>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}
