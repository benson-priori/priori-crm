import type { LucideIcon } from "lucide-react";
import type { ComponentProps } from "react";
import { Link } from "react-router-dom";

import {
  buttonClass,
  type ButtonSize,
  type ButtonVariant,
} from "@/components/ui/button-class";
import { Spinner } from "@/components/ui/Spinner";

interface Look {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Shown before the text. */
  icon?: LucideIcon;
}

type ButtonProps = ComponentProps<"button"> &
  Look & {
    /** The action is running: it cannot be pressed again. */
    pending?: boolean;
  };

export function Button({
  variant,
  size,
  icon: Icon,
  pending = false,
  disabled,
  className,
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      type="button"
      {...props}
      disabled={disabled || pending}
      aria-busy={pending || undefined}
      className={buttonClass({ variant, size, className })}
    >
      {pending ? <Spinner /> : Icon && <Icon size={14} aria-hidden />}
      {children}
    </button>
  );
}

export function ButtonLink({
  variant,
  size,
  icon: Icon,
  className,
  children,
  ...props
}: ComponentProps<typeof Link> & Look) {
  return (
    <Link {...props} className={buttonClass({ variant, size, className })}>
      {Icon && <Icon size={14} aria-hidden />}
      {children}
    </Link>
  );
}

/** A button with only an icon. `label` is read out and shown on hover. */
export function IconButton({
  icon: Icon,
  label,
  variant = "ghost",
  size,
  className,
  ...props
}: Omit<ComponentProps<"button">, "children" | "aria-label"> & {
  icon: LucideIcon;
  label: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
}) {
  return (
    <button
      type="button"
      title={label}
      {...props}
      aria-label={label}
      className={buttonClass({ variant, size, square: true, className })}
    >
      <Icon size={16} aria-hidden />
    </button>
  );
}
