import { CircleCheck, TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";

import { Money } from "@/components/ui/Figures";
import { usePageLink } from "@/hooks/usePageLink";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/formats";
import { SECTIONS } from "@/lib/sections";
import type { Dashboard } from "@/services/dashboard";

const CHIP =
  "inline-flex flex-wrap items-center gap-x-1.5 rounded-full px-3 py-1.5 text-xs";

/** In the order they matter. Each opens the list of exactly these. */
const KINDS = [
  {
    key: "overdue_invoices",
    section: SECTIONS.invoices,
    noun: ["overdue invoice", "overdue invoices"],
    look: "bg-bad-bg text-bad",
  },
  {
    key: "overdue_bills",
    section: SECTIONS.expenses,
    noun: ["overdue expense", "overdue expenses"],
    look: "bg-warn-bg text-warn",
  },
  {
    key: "orders_awaiting_action",
    section: SECTIONS.purchaseOrders,
    noun: ["order awaiting action", "orders awaiting action"],
    look: "bg-revenue-bg text-revenue",
  },
  {
    key: "invoices_due_soon",
    section: SECTIONS.invoices,
    noun: ["invoice due in 14 days", "invoices due in 14 days"],
    look: "bg-info-bg text-info",
  },
  {
    key: "bills_due_soon",
    section: SECTIONS.expenses,
    noun: ["expense due in 14 days", "expenses due in 14 days"],
    look: "bg-info-bg text-info",
  },
] as const;

/** What someone should look at today, whatever period is shown. */
export function Attention({
  attention,
  currency,
}: {
  attention: Dashboard["attention"];
  currency: string;
}) {
  const link = usePageLink();
  const chips = KINDS.flatMap(({ key, section, noun, look }) => {
    const { count, amount, statuses, due_date_to } = attention[key];
    const to = link(section, { currency, statuses, dueDateTo: due_date_to });
    return count > 0 && to
      ? [{ key, count, amount, to, look, noun: noun[count === 1 ? 0 : 1] }]
      : [];
  });
  return (
    <section
      aria-label="Needs attention"
      className="mb-4 flex flex-wrap items-center gap-2"
    >
      <h2 className="me-1 inline-flex items-center gap-1.5 font-body text-sm font-medium">
        <TriangleAlert size={14} aria-hidden className="text-muted" />
        Needs attention
      </h2>
      {chips.map(({ key, count, amount, to, look, noun }) => (
        <Link key={key} to={to} className={cn(CHIP, look, "hover:underline")}>
          <span className="figures font-semibold">{formatNumber(count)}</span>
          {noun}
          <Money amount={amount} currency={currency} />
        </Link>
      ))}
      {chips.length === 0 && (
        <span className={cn(CHIP, "bg-ok-bg text-ok")}>
          <CircleCheck size={13} aria-hidden />
          All clear: nothing is overdue or waiting
        </span>
      )}
    </section>
  );
}
