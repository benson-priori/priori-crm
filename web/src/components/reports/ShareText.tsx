import { shareOf } from "@/lib/reports/figures";

/** How much of a total a row is, as a bar with its percentage. */
export function ShareText({ part, whole }: { part: string; whole: string }) {
  const share = shareOf(part, whole);
  if (share === null) return "—";
  return (
    <span className="inline-flex items-center gap-2 text-xs text-muted">
      <span
        aria-hidden
        className="h-1.5 w-24 overflow-hidden rounded-full bg-neutral-bg max-md:hidden"
      >
        <span
          className="block h-full rounded-full bg-accent"
          style={{ width: `${Math.min(100, Math.max(0, share))}%` }}
        />
      </span>
      <span className="figures">{share}%</span>
    </span>
  );
}
