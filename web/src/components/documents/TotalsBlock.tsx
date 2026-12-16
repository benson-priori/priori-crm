import { Money } from "@/components/ui/Figures";
import { cn } from "@/lib/cn";
import { isZero } from "@/lib/numbers";

/** What a document comes to, as the API added it up. */
export function TotalsBlock({
  currency,
  totals,
  stale = false,
}: {
  currency: string;
  totals: {
    subtotal: string;
    discount_value: string;
    tax_total: string;
    total_due: string;
  };
  /** It is being added up again. */
  stale?: boolean;
}) {
  const row = "flex items-baseline justify-between gap-4";
  return (
    <dl
      aria-busy={stale}
      className={cn(
        "flex flex-col gap-2 text-sm transition-opacity",
        stale && "opacity-60"
      )}
    >
      <div className={row}>
        <dt className="text-muted">Subtotal</dt>
        <dd>
          <Money amount={totals.subtotal} currency={currency} />
        </dd>
      </div>
      {!isZero(totals.discount_value) && (
        <div className={row}>
          <dt className="text-muted">Discount</dt>
          <dd>
            − <Money amount={totals.discount_value} currency={currency} />
          </dd>
        </div>
      )}
      <div className={row}>
        <dt className="text-muted">Tax</dt>
        <dd>
          <Money amount={totals.tax_total} currency={currency} />
        </dd>
      </div>
      <div className={cn(row, "border-t border-line pt-2.5 text-head")}>
        <dt className="font-medium">Total</dt>
        <dd className="font-heading text-lg font-semibold">
          <Money amount={totals.total_due} currency={currency} />
        </dd>
      </div>
    </dl>
  );
}
