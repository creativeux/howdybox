import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import { Link, type LinkProps } from "react-router-dom";

export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";

function buttonClass(variant: ButtonVariant, block: boolean, extra?: string) {
  return ["hb-btn", `hb-btn-${variant}`, block && "fa-block", extra]
    .filter(Boolean)
    .join(" ");
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** `primary` is the one main action of a screen. Default `secondary`. */
  variant?: ButtonVariant;
  /** Fill the width of the container. */
  block?: boolean;
  ref?: Ref<HTMLButtonElement>;
  children: ReactNode;
}

export function Button({
  variant = "secondary",
  block = false,
  className,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClass(variant, block, className)}
      {...rest}
    />
  );
}

export interface ButtonLinkProps extends LinkProps {
  variant?: ButtonVariant;
  block?: boolean;
}

/** A navigation link that looks like a button. */
export function ButtonLink({
  variant = "secondary",
  block = false,
  className,
  ...rest
}: ButtonLinkProps) {
  return <Link className={buttonClass(variant, block, className)} {...rest} />;
}
