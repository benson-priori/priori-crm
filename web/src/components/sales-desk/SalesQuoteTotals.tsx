import { Money } from "@/components/ui/Figures";
import { cn } from "@/lib/cn";
import { isZero } from "@/lib/numbers";
import type { SalesQuotePreview } from "@/services/sales-quotes";

/** What a quote comes to, before tax, as the API added it up. */
export function SalesQuoteTotals({
  totals,
  stale = false,
}: {
  totals: Omit<SalesQuotePreview, "lines">;
  /** It is being added up again. */
  stale?: boolean;
}) {
  const { currency } = totals;
  const rows = [
    { label: "List price", amount: totals.list_total },
    { label: "Discount", amount: totals.discount_total, less: true },
    { label: "Each year", amount: totals.annual_total },
    { label: "Once", amount: totals.one_off_total },
  ].filter(({ amount }) => !isZero(amount));
  return (
    <dl
      aria-busy={stale}
      className={cn(
        "flex flex-col gap-2 text-sm transition-opacity",
        stale && "opacity-60"
      )}
    >
      {rows.map(({ label, amount, less }) => (
        <div
          key={label}
          className="flex items-baseline justify-between gap-4"
        >
          <dt className="text-muted">{label}</dt>
          <dd>
            {less && "− "}
            <Money amount={amount} currency={currency} />
          </dd>
        </div>
      ))}
      <div className="flex items-baseline justify-between gap-4 border-t border-line pt-2.5 text-head">
        <dt className="font-medium">First year</dt>
        <dd className="font-heading text-lg font-semibold">
          <Money amount={totals.total} currency={currency} />
        </dd>
      </div>
      <p className="text-xs text-muted">Before tax</p>
    </dl>
  );
}
