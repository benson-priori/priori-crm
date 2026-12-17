import { Link } from "react-router-dom";

import { AmountText, DateText } from "@/components/ui/Figures";
import { Pagination } from "@/components/ui/Pagination";
import { ErrorState, LoadingState } from "@/components/ui/States";
import { useList } from "@/hooks/useList";
import { usePageLink } from "@/hooks/usePageLink";
import { errorMessage } from "@/lib/errors";
import { subtractAmounts } from "@/lib/numbers";
import type { Query } from "@/lib/query";
import { SECTIONS } from "@/lib/sections";
import type { ReportPath } from "@/services/reports";

/** An invoice, an expense or a payment on one. */
export interface LineTransaction {
  source_type: "invoice" | "expense";
  source_id: string;
  date: string;
  reference: string;
  party_name: string;
  amount: string;
}

/**
 * What one line of a statement adds up. Each leads to its invoice or
 * expense.
 */
export function LineTransactions<T extends LineTransaction>({
  path,
  query,
  detail,
  paidOut = false,
}: {
  path: ReportPath;
  /** The very report, and the line in it. */
  query: Query;
  /** Who it was with, or more. */
  detail: (row: T) => string;
  /** The API's amounts are below zero, and the line's own is not. */
  paidOut?: boolean;
}) {
  const link = usePageLink();
  const list = useList<T>(`${path}/transactions`, { fixed: query });
  if (list.error) {
    return (
      <ErrorState message={errorMessage(list.error)} onRetry={list.reload} />
    );
  }
  if (list.loading) return <LoadingState />;
  return (
    <div
      aria-busy={list.refreshing}
      className="border-t border-line px-4 pt-1 pb-3 md:ps-9.5"
    >
      <ul>
        {list.items.map((row) => {
          const { source_type, source_id, reference, date, amount } = row;
          const to = link(
            source_type === "invoice" ? SECTIONS.invoices : SECTIONS.expenses,
            undefined,
            `/${source_id}`
          );
          return (
            <li
              key={`${source_id}/${reference}`}
              className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 border-b border-line py-2 last:border-0 md:grid-cols-[7rem_6.5rem_minmax(0,1fr)_auto]"
            >
              {to ? (
                <Link to={to} className="font-medium text-accent hover:underline">
                  {reference}
                </Link>
              ) : (
                <span className="font-medium text-head">{reference}</span>
              )}
              <span className="text-muted max-md:order-3">
                <DateText value={date} />
              </span>
              <span className="break-words max-md:order-4 max-md:col-span-2">
                {detail(row)}
              </span>
              <span className="text-end text-head max-md:order-2">
                <AmountText
                  amount={paidOut ? subtractAmounts("0", amount) : amount}
                />
              </span>
            </li>
          );
        })}
      </ul>
      <Pagination metadata={list.metadata} onPage={list.setPage} stay />
    </div>
  );
}
