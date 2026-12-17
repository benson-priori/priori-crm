import { Download } from "lucide-react";
import type { ReactNode } from "react";

import { DocumentList } from "@/components/documents/DocumentList";
import { PartyFilter } from "@/components/documents/PartyFilter";
import { StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { FilterSelect } from "@/components/ui/ListFilters";
import { ActionMenu } from "@/components/ui/Menu";
import { PeriodFilter } from "@/components/ui/PeriodFilter";
import { useExpenseActions } from "@/hooks/useExpenseActions";
import { useList } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { amountsOf, countOf } from "@/lib/documents/totals";
import { DOCUMENT_FILTERS, DUE_FILTERS, STATUS_FILTERS } from "@/lib/filters";
import { plural } from "@/lib/formats";
import type { StatusOf } from "@/lib/statuses";
import { CATEGORY_OPTIONS } from "@/lib/vendors/form";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getExpenseCounts,
  getExpenseSpending,
  getExpenseTotals,
  type ExpenseCounts,
  type ExpenseRow,
  type ExpenseSpending,
  type ExpenseTotals,
} from "@/services/expenses";
import type { Vendor } from "@/services/vendors";

const FILTERS = [
  ...DOCUMENT_FILTERS,
  ...DUE_FILTERS,
  "vendorId",
  "category",
];

/** Every expense, or only those from one vendor. */
export function ExpenseList({
  vendor,
  onChanged,
  header,
}: {
  vendor?: Vendor;
  /** Something changed what is owed. */
  onChanged?: () => void;
  /** What is above the list. `add` opens the dialog that adds one, if it can be. */
  header?: (add: (() => void) | false) => ReactNode;
}) {
  const { can } = useOrganisation();
  const list = useList<ExpenseRow>("expenses", {
    filters: FILTERS,
    ...(vendor && { fixed: { vendorId: vendor.id } }),
  });
  // The tabs and the figures are of the same expenses as the other filters.
  const query = list.narrowing(STATUS_FILTERS);
  const key = JSON.stringify(query);
  const counts = useResource(`expense-counts?${key}`, (signal) =>
    getExpenseCounts(query, signal)
  );
  // A vendor's page has what is owed to them above the tabs.
  const owed = useResource(vendor ? null : `expense-totals?${key}`, (signal) =>
    getExpenseTotals(query, signal)
  );
  const spent = useResource(
    can({ role: "manager" }) ? `expense-spending?${key}` : null,
    (signal) => getExpenseSpending(query, signal)
  );
  const { busy, items, dialogs, actOnAll, pdf, add } = useExpenseActions({
    onChanged: () => {
      list.reload();
      counts.reload();
      owed.reload();
      spent.reload();
      onChanged?.();
    },
  });

  const count = counts.data;
  const tab = (value: keyof ExpenseCounts, label: string) => ({
    value: value === "all" ? "" : value,
    label,
    count: count?.[value],
  });

  return (
    <>
      {header?.(add && (() => add(vendor)))}
      <Figures owed={owed.data} spent={spent.data} />
      <DocumentList
        path="expenses"
        noun="expenses"
        list={list}
        flagged={({ is_overdue }) => is_overdue}
        tabs={[
          tab("all", "All"),
          tab("pending", "Unpaid"),
          tab("partial", "Partially paid"),
          tab("overdue", "Overdue"),
          tab("paid", "Paid"),
          ...(count?.canceled || list.filter("status") === "canceled"
            ? [tab("canceled", "Cancelled")]
            : []),
        ]}
        columns={[
          {
            key: "number",
            header: "Expense",
            cell: ({ expense_reference, vendor_reference }) => (
              <span>
                <span className="whitespace-nowrap">{expense_reference}</span>
                {vendor_reference && (
                  <span className="block text-xs font-normal break-all text-muted">
                    {vendor_reference}
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "what",
            header: vendor ? "What for" : "Vendor",
            cell: ({ vendor_name, description, category }) => (
              <span className="min-w-0 break-words max-md:text-end">
                {vendor ? description : vendor_name}
                <span className="block text-xs text-muted">
                  {vendor ? category : description}
                </span>
              </span>
            ),
          },
          {
            key: "date",
            header: "Date",
            cell: ({ expense_date }) => <DateText value={expense_date} />,
          },
          {
            key: "due",
            header: "Due",
            cell: ({ due_date, status }) => (
              <span className="max-md:text-end">
                <DateText value={due_date} />
                {status !== "paid" && status !== "canceled" && (
                  <span className="block">
                    <DueText date={due_date} />
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "total",
            header: "Total",
            align: "end",
            cell: ({ total_due, currency }) => (
              <Money amount={total_due} currency={currency} />
            ),
          },
          {
            key: "balance",
            header: "Balance",
            align: "end",
            cell: ({ balance_due, currency, status }) =>
              status === "canceled" ? (
                "—"
              ) : (
                <Money amount={balance_due} currency={currency} />
              ),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status }) => (
              <StatusBadge
                kind="expense"
                status={status as StatusOf<"expense">}
              />
            ),
          },
        ]}
        rowName={({ expense_reference }) => expense_reference}
        actions={(expense) => (
          <ActionMenu
            label={`Actions for ${expense.expense_reference}`}
            items={items(expense)}
          />
        )}
        bulk={(rows) => (
          <Button
            size="sm"
            icon={Download}
            disabled={Boolean(busy)}
            onClick={() =>
              void actOnAll(rows, pdf, {
                name: ({ expense_reference }) => expense_reference,
                noun: "expense",
                done: "downloaded",
              })
            }
          >
            PDFs
          </Button>
        )}
        empty={{
          title: "No expenses yet",
          message: vendor
            ? "The bills you get from them show here."
            : "Add the first bill, or make one from a purchase order.",
        }}
      >
        {!vendor && <PartyFilter party="vendor" list={list} />}
        <FilterSelect
          list={list}
          name="category"
          label="Category"
          all="All categories"
          options={CATEGORY_OPTIONS}
        />
        <PeriodFilter list={list} />
      </DocumentList>
      {dialogs}
    </>
  );
}

/** What is owed, and for managers what was spent, per currency. */
function Figures({
  owed = [],
  spent = [],
}: {
  owed: readonly ExpenseTotals[] | undefined;
  spent: readonly ExpenseSpending[] | undefined;
}) {
  if (owed.length === 0 && spent.length === 0) return null;
  const late = countOf(owed, "overdue_count");
  return (
    <FigureStrip
      label="Expenses"
      figures={[
        ...(owed.length
          ? [
              {
                label: "You owe",
                value: <MoneyList amounts={amountsOf(owed, "outstanding")} />,
                note: plural(countOf(owed, "outstanding_count"), "expense"),
              },
              {
                label: "Overdue",
                value: <MoneyList amounts={amountsOf(owed, "overdue")} />,
                note: plural(late, "expense"),
                tone: late ? ("bad" as const) : undefined,
              },
            ]
          : []),
        ...(spent.length
          ? [
              {
                label: "Total",
                value: <MoneyList amounts={amountsOf(spent, "total")} />,
                note: plural(countOf(spent, "count"), "expense"),
              },
              {
                label: "Excluding VAT",
                value: <MoneyList amounts={amountsOf(spent, "net")} />,
                note: "As in the income statement",
              },
              {
                label: "Paid",
                value: <MoneyList amounts={amountsOf(spent, "paid")} />,
              },
            ]
          : []),
      ]}
    />
  );
}
