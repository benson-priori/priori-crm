/**
 * Text controls. Put each inside a Field, which gives it its label, and pass
 * react-hook-form's `register(...)` straight on.
 */
import { ChevronDown, Eye, EyeOff, Search, X } from "lucide-react";
import { useState, type ComponentProps, type ReactNode } from "react";

import { cn } from "@/lib/cn";

const CONTROL =
  "w-full min-w-0 rounded-button border border-line-2 bg-surface px-3 text-field text-head shadow-control transition-colors placeholder:text-muted hover:border-line-3 focus:border-accent focus:outline-2 focus:outline-offset-0 focus:outline-accent-200 disabled:cursor-not-allowed disabled:bg-band disabled:text-muted aria-invalid:border-bad md:text-base";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      {...props}
      className={cn(
        CONTROL,
        "h-9.5",
        props.type === "number" && "figures text-right",
        className
      )}
    />
  );
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea rows={3} {...props} className={cn(CONTROL, "py-2", className)} />
  );
}

/** The browser's own list: it works with every keyboard, phone and reader. */
export function Select({ className, ...props }: ComponentProps<"select">) {
  return (
    <div className={cn("relative", className)}>
      <select {...props} className={cn(CONTROL, "h-9.5 appearance-none pe-9")} />
      <ChevronDown
        size={14}
        aria-hidden
        className="pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-muted"
      />
    </div>
  );
}

/** The choices of a Select, from a list. */
export function Options({
  options,
}: {
  options: readonly { value: string | number; label: string }[];
}) {
  return options.map(({ value, label }) => (
    <option key={value} value={value}>
      {label}
    </option>
  ));
}

export function PasswordInput(props: Omit<ComponentProps<"input">, "type">) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <div className="relative">
      <input
        {...props}
        type={shown ? "text" : "password"}
        spellCheck={false}
        autoCapitalize="none"
        className={cn(CONTROL, "h-9.5 pe-11")}
      />
      <button
        type="button"
        onClick={() => setShown(!shown)}
        aria-label={shown ? "Hide password" : "Show password"}
        className="absolute inset-y-0 end-0 grid w-10 place-items-center rounded-button text-muted hover:text-head"
      >
        <Icon size={16} aria-hidden />
      </button>
    </div>
  );
}

/** A six-digit code. One field, so pasting and phone autofill just work. */
export function CodeInput(props: ComponentProps<"input">) {
  return (
    <input
      {...props}
      type="text"
      inputMode="numeric"
      autoComplete="one-time-code"
      maxLength={6}
      className={cn(
        CONTROL,
        "figures h-13 text-center font-heading text-2xl font-semibold tracking-[0.5em]"
      )}
    />
  );
}

export function SearchInput({
  value,
  onChange,
  label,
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  /** What is searched, such as "Search customers". */
  label: string;
  className?: string;
}) {
  return (
    <div role="search" className={cn("relative w-full md:w-65", className)}>
      <Search
        size={14}
        aria-hidden
        className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-subtle"
      />
      <input
        type="text"
        inputMode="search"
        enterKeyHint="search"
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && value) onChange("");
        }}
        className={cn(CONTROL, "h-9 ps-8.5 pe-9")}
      />
      {value && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => onChange("")}
          className="absolute inset-y-0 end-0 grid w-9 place-items-center rounded-button text-muted hover:text-head"
        >
          <X size={14} aria-hidden />
        </button>
      )}
    </div>
  );
}

type ChoiceProps = Omit<ComponentProps<"input">, "type" | "className"> & {
  label: ReactNode;
  hint?: ReactNode;
};

function Choice({
  type,
  label,
  hint,
  ...props
}: ChoiceProps & { type: "checkbox" | "radio" }) {
  return (
    <label className="inline-flex w-fit items-start gap-2 text-base text-head has-disabled:cursor-not-allowed has-disabled:text-muted">
      <input
        {...props}
        type={type}
        className="mt-px size-4 shrink-0 accent-accent"
      />
      <span>
        {label}
        {hint && <span className="block text-xs text-muted">{hint}</span>}
      </span>
    </label>
  );
}

export const Checkbox = (props: ChoiceProps) => (
  <Choice {...props} type="checkbox" />
);

/** Put radios of one question in a Fieldset. */
export const Radio = (props: ChoiceProps) => <Choice {...props} type="radio" />;
