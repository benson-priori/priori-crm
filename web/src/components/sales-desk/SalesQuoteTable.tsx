import type { ReactNode } from "react";

import { StatusBadge } from "@/components/ui/Badge";
import { ListTable, type Column } from "@/components/ui/DataTable";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu, type MenuItems } from "@/components/ui/Menu";
import type { List } from "@/hooks/useList";
import { SECTIONS } from "@/lib/sections";
import type { SalesQuoteRow } from "@/services/sales-quotes";

const COMPANY: Column<SalesQuoteRow> = {
  key: "company",
  header: "Company",
  cell: ({ company }) => company.name,
};

/** Quotes with what they come to and how they were answered. */
export function SalesQuoteTable({
  list,
  items,
  ofCompany = false,
  empty,
}: {
  list: List<SalesQuoteRow>;
  items: (quote: SalesQuoteRow) => MenuItems;
  /** All of one company, so it is not named on each row. */
  ofCompany?: boolean;
  empty: { title: string; message?: string; action?: ReactNode };
}) {
  return (
    <ListTable
      label="Quotes"
      list={list}
      rowKey={({ id }) => id}
      rowLink={({ id }) => `${SECTIONS.deskQuotes.path}/${id}`}
      columns={[
        {
          key: "number",
          header: "Quote",
          cell: ({ quote_number, deal }) => (
            <span className="block min-w-0 break-words">
              {quote_number}
              <span className="block text-xs font-normal text-muted">
                {deal.name}
              </span>
            </span>
          ),
        },
        ...(ofCompany ? [] : [COMPANY]),
        {
          key: "owner",
          header: "Owner",
          cell: ({ owner }) => (
            <span className="whitespace-nowrap">{owner.name}</span>
          ),
        },
        {
          key: "valid",
          header: "Valid until",
          cell: ({ valid_until, status }) => (
            <span className="max-md:text-end">
              <DateText value={valid_until} />
              {(status === "draft" || status === "sent") && (
                <span className="block">
                  <DueText date={valid_until} />
                </span>
              )}
            </span>
          ),
        },
        {
          key: "total",
          header: "First year",
          align: "end",
          cell: ({ total, currency }) => (
            <Money amount={total} currency={currency} />
          ),
        },
        {
          key: "status",
          header: "Status",
          cell: ({ status, synced_quote }) => (
            <span className="max-md:text-end">
              <StatusBadge kind="salesQuote" status={status} />
              {synced_quote && (
                <span className="mt-0.5 block text-xs text-muted">
                  {synced_quote.quote_reference}
                </span>
              )}
            </span>
          ),
        },
      ]}
      actions={(quote) => (
        <ActionMenu
          label={`Actions for ${quote.quote_number}`}
          items={items(quote)}
        />
      )}
      empty={empty}
    />
  );
}
