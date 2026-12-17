import { TotalsBlock } from "@/components/documents/TotalsBlock";
import type { LiveTotals as Live } from "@/hooks/useTotals";
import { errorMessage } from "@/lib/errors";

/** The totals of what is being typed, or why there are none yet. */
export function LiveTotals({
  live,
  currency,
  empty,
}: {
  live: Live;
  currency: string;
  empty: string;
}) {
  return (
    <div aria-live="polite">
      {live.error ? (
        <p className="text-sm text-bad">{errorMessage(live.error)}</p>
      ) : live.totals ? (
        <TotalsBlock
          currency={currency}
          totals={live.totals}
          stale={live.stale}
        />
      ) : (
        <p className="text-sm text-muted">{empty}</p>
      )}
    </div>
  );
}
