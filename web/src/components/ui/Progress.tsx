import { cn } from "@/lib/cn";

/** How much is done, as a bar with its words beside it. */
export function Progress({
  percent,
  label,
  className,
}: {
  percent: number;
  /** "3 of 8". */
  label: string;
  className?: string;
}) {
  return (
    <span className={cn("flex items-center gap-2.5", className)}>
      <span
        aria-hidden
        className="h-1.5 w-20 grow overflow-hidden rounded-full bg-line"
      >
        <span
          className={cn(
            "block h-full rounded-full",
            percent === 100 ? "bg-ok" : "bg-accent"
          )}
          style={{ width: `${percent}%` }}
        />
      </span>
      <span className="text-xs whitespace-nowrap text-muted">{label}</span>
    </span>
  );
}
