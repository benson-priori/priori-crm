import type { PaymentSide } from "@/components/payments/sides";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import type { List } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { plural } from "@/lib/formats";
import type { PaymentTotal } from "@/services/payments";

type Filters = Readonly<Record<string, string | undefined>>;

/** What the payments in a list add up to, per currency. For managers. */
export function PaymentTotals<T>({
  list,
  filters,
  fixed,
  load,
  side,
}: {
  list: List<T>;
  /** Those the list has, so the figures are of the same payments. */
  filters: readonly string[];
  fixed?: Filters;
  load: (query: Filters, signal: AbortSignal) => Promise<PaymentTotal[]>;
  side: PaymentSide;
}) {
  const label = list.filter("state") === "voided" ? "Voided" : side.done;
  const query = {
    ...Object.fromEntries(
      [...filters, "search"].map((name) => [name, list.filter(name)])
    ),
    ...fixed,
  };
  const totals = useResource(
    `payment-totals/${label}?${JSON.stringify(query)}`,
    (signal) => load(query, signal)
  );
  if (!totals.data?.length) return null;
  return (
    <FigureStrip
      label={label}
      figures={totals.data.map(({ currency, amount, count }) => ({
        label: `${label} in ${currency}`,
        value: <MoneyList amounts={[{ currency, amount }]} />,
        note: plural(count, "payment"),
      }))}
    />
  );
}
