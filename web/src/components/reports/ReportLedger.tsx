import type { ReactNode } from "react";

import { StatusBadge } from "@/components/ui/Badge";
import { ListTable, type Column } from "@/components/ui/DataTable";
import { AmountText, DateText } from "@/components/ui/Figures";
import { ListToolbar } from "@/components/ui/ListFilters";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { isNegative } from "@/lib/numbers";
import type { Query } from "@/lib/query";
import { COUNTED, statusLook } from "@/lib/statuses";
import { getReportCounts, type ReportPath } from "@/services/reports";

interface Entry {
  id: string;
  reference: string;
  date: string;
  status: string;
  tax: string;
  amount: string;
  amount_paid: string;
  balance_due: string;
}

const NOUNS = { invoice: "invoices", expense: "expenses" } as const;

/**
 * The invoices or expenses a report adds up, as they stood on its last day.
 * Each opens its own page.
 */
export function ReportLedger<T extends Entry>({
  path,
  kind,
  query,
  columns,
  net,
  totals,
  rowLink,
}: {
  path: ReportPath;
  kind: keyof typeof NOUNS;
  /** The very report it belongs to. */
  query: Query;
  /** After the number and the date, such as the customer. */
  columns: readonly Column<T>[];
  net: (row: T) => string;
  /** Of the whole report. Not shown while the rows are only some of it. */
  totals: { net: string; tax: string; amount: string };
  rowLink: ((row: T) => string) | undefined;
}) {
  const noun = NOUNS[kind];
  const list = useList<T>(`${path}/ledger`, {
    filters: ["status"],
    fixed: query,
  });
  const counted = list.narrowing(["status"]);
  const counts = useResource(
    `${path}/counts?${JSON.stringify(counted)}`,
    (signal) => getReportCounts(path, counted, signal)
  );
  const amount = (
    key: string,
    header: string,
    cell: (row: T) => ReactNode,
    total?: string
  ): Column<T> => ({
    key,
    header,
    cell,
    align: "end",
    ...(total !== undefined &&
      !list.narrowed && { total: <AmountText amount={total} /> }),
  });
  return (
    <>
      <ListToolbar
        list={list}
        searchLabel={`Search ${noun}`}
        tabs={[
          { value: "", label: "All", count: counts.data?.all },
          ...COUNTED[kind].map((status) => ({
            value: status,
            label: statusLook(kind, status).label,
            count: counts.data?.[status],
          })),
        ]}
      />
      <ListTable
        label={noun}
        list={list}
        rowKey={({ id }) => id}
        {...(rowLink && { rowLink })}
        flagged={({ status }) => status === "overdue"}
        columns={[
          {
            key: "reference",
            header: kind === "invoice" ? "Invoice" : "Expense",
            cell: ({ reference }) => (
              <span className="whitespace-nowrap">{reference}</span>
            ),
          },
          {
            key: "date",
            header: "Date",
            cell: ({ date }) => <DateText value={date} />,
          },
          ...columns,
          amount(
            "net",
            "Net",
            (row) => <AmountText amount={net(row)} />,
            totals.net
          ),
          amount(
            "tax",
            "VAT",
            (row) => <AmountText amount={row.tax} />,
            totals.tax
          ),
          amount(
            "amount",
            "Total",
            (row) => <AmountText amount={row.amount} />,
            totals.amount
          ),
          amount("paid", "Paid", (row) => (
            <AmountText amount={row.amount_paid} />
          )),
          amount("balance", "Balance", ({ balance_due, status }) => (
            <span
              className={
                isNegative(balance_due)
                  ? "text-ok"
                  : status === "overdue"
                    ? "text-bad"
                    : "text-head"
              }
            >
              <AmountText amount={balance_due} />
            </span>
          )),
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => (
              <StatusBadge kind={kind} status={status as "paid"} />
            ),
          },
        ]}
        empty={{
          title: `No ${noun} in this period`,
          message: "Try another period or currency.",
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} stay />
    </>
  );
}
