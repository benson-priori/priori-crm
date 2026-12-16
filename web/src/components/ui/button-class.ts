import { cn } from "@/lib/cn";

export type ButtonVariant = "primary" | "secondary" | "soft" | "ghost" | "danger";
export type ButtonSize = "md" | "sm";

const BASE =
  "inline-flex shrink-0 items-center justify-center gap-1.75 border font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-45 [&_svg]:shrink-0";

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "border-accent-hover bg-linear-to-b from-accent to-accent-hover text-white shadow-control enabled:hover:from-accent-hover [a&]:hover:from-accent-hover",
  secondary:
    "border-line-2 bg-surface text-head shadow-control enabled:hover:border-line-3 enabled:hover:bg-band [a&]:hover:border-line-3 [a&]:hover:bg-band",
  soft: "border-accent-100 bg-accent-50 text-accent enabled:hover:bg-accent-100 [a&]:hover:bg-accent-100",
  ghost:
    "border-transparent text-muted enabled:hover:bg-neutral-bg enabled:hover:text-head [a&]:hover:bg-neutral-bg [a&]:hover:text-head",
  danger:
    "border-bad bg-bad text-white shadow-control enabled:hover:bg-bad-hover [a&]:hover:bg-bad-hover",
};

const SIZES: Record<ButtonSize, string> = {
  md: "h-9 rounded-button text-sm",
  sm: "h-7.5 rounded-lg text-xs",
};

const PADDING: Record<ButtonSize, string> = { md: "px-3.5", sm: "px-2.5" };
const SQUARE: Record<ButtonSize, string> = { md: "w-9", sm: "w-7.5" };

/** The look shared by buttons and by links that look like one. */
export function buttonClass({
  variant = "secondary",
  size = "md",
  square = false,
  className,
}: {
  variant?: ButtonVariant | undefined;
  size?: ButtonSize | undefined;
  square?: boolean;
  className?: string | undefined;
}): string {
  return cn(
    BASE,
    VARIANTS[variant],
    SIZES[size],
    (square ? SQUARE : PADDING)[size],
    className
  );
}
