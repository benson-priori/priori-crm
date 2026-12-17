import { useId, type ReactNode } from "react";

import { cn } from "@/lib/cn";

/** What a control needs to be tied to its label, hint and error. */
export interface ControlProps {
  id: string;
  "aria-describedby": string | undefined;
  "aria-invalid": true | undefined;
  "aria-required": true | undefined;
}

export interface FieldProps {
  label: string;
  /** Spread the props on the control: `{(control) => <Input {...control} />}`. */
  children: (control: ControlProps) => ReactNode;
  error?: string | undefined;
  hint?: ReactNode;
  required?: boolean;
  /** Beside the label, such as a link. */
  aside?: ReactNode;
  className?: string;
}

export function Field({
  label,
  children,
  error,
  hint,
  required = false,
  aside,
  className,
}: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint && hintId, error && errorId].filter(Boolean);
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-sm font-medium text-head">
          {label}
          {required && (
            <span className="text-bad" aria-hidden>
              {" "}
              *
            </span>
          )}
        </label>
        {aside}
      </div>
      {children({
        id,
        "aria-describedby": describedBy.join(" ") || undefined,
        "aria-invalid": error ? true : undefined,
        "aria-required": required || undefined,
      })}
      {hint && (
        <p id={hintId} className="text-xs text-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="text-xs text-bad">
          {error}
        </p>
      )}
    </div>
  );
}

interface FieldsetProps {
  legend: string;
  children: ReactNode;
  error?: string | undefined;
  className?: string;
}

/** A question answered by several controls, such as radio buttons. */
export function Fieldset({ legend, children, error, className }: FieldsetProps) {
  const errorId = useId();
  return (
    <fieldset
      aria-describedby={error ? errorId : undefined}
      className={cn("min-w-0", className)}
    >
      <legend className="mb-1.5 text-sm font-medium text-head">{legend}</legend>
      <div className="flex flex-col gap-2">{children}</div>
      {error && (
        <p id={errorId} role="alert" className="mt-1.5 text-xs text-bad">
          {error}
        </p>
      )}
    </fieldset>
  );
}

/** Fields side by side, below each other on phones. */
export function FieldGrid({
  columns = 2,
  children,
}: {
  columns?: 2 | 3 | 4;
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        "grid items-start gap-4 sm:grid-cols-2",
        columns === 3 && "lg:grid-cols-3",
        columns === 4 && "lg:grid-cols-4"
      )}
    >
      {children}
    </div>
  );
}
