import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Icon } from "./Icon";

/** A card holding a stack of rows. */
export function List({ children }: { children: ReactNode }) {
  return <div className="hb-card hb-list">{children}</div>;
}

export interface ListRowProps {
  /** An avatar or icon disc at the start of the row. */
  leading?: ReactNode;
  title: ReactNode;
  subtitle?: ReactNode;
  /** A badge, a time or an action at the end of the row. */
  trailing?: ReactNode;
  /** Makes the whole row a link, with a chevron. */
  to?: string;
}

export function ListRow({
  leading,
  title,
  subtitle,
  trailing,
  to,
}: ListRowProps) {
  const content = (
    <>
      {leading}
      <span className="hb-grow">
        <span className="hb-name">{title}</span>
        {subtitle && <span className="hb-sub">{subtitle}</span>}
      </span>
      {trailing}
    </>
  );
  if (to) {
    return (
      <Link className="hb-row fa-rowlink" to={to}>
        {content}
        <Icon name="chevron-right" />
      </Link>
    );
  }
  return <div className="hb-row">{content}</div>;
}

/** The round disc that carries a row's icon. */
export function IconDisc({
  children,
  tone,
}: {
  children: ReactNode;
  tone?: "missed" | "blocked";
}) {
  return (
    <span className={tone ? `hb-dir hb-dir-${tone}` : "hb-dir"}>
      {children}
    </span>
  );
}

export interface KeyValueRowProps {
  label: string;
  children: ReactNode;
  trailing?: ReactNode;
}

/** A labelled fact inside a `List`. */
export function KeyValueRow({ label, children, trailing }: KeyValueRowProps) {
  return (
    <div className="fa-kv">
      <span>
        <span className="fa-small" style={{ display: "block" }}>
          {label}
        </span>
        {children}
      </span>
      {trailing}
    </div>
  );
}
