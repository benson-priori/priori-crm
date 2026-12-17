import { Download, SendHorizontal, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { DocumentList } from "@/components/documents/DocumentList";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { useInvoiceActions, invoiceAllows } from "@/hooks/useInvoiceActions";
import { useList } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { amountsOf, countOf } from "@/lib/documents/totals";
import { DOCUMENT_FILTERS, DUE_FILTERS, STATUS_FILTERS } from "@/lib/filters";
import { plural } from "@/lib/formats";
import { isNegative, subtractAmounts } from "@/lib/numbers";
import type { StatusOf } from "@/lib/statuses";
import { useConfirm } from "@/providers/feedback-context";
import {
  deleteInvoice,
  getInvoiceCounts,
  getInvoiceTotals,
  markInvoiceSent,
  type InvoiceRow,
  type InvoiceTotals,
} from "@/services/invoices";

const FILTERS = [...DOCUMENT_FILTERS, ...DUE_FILTERS];

const WORDS = {
  name: (row: InvoiceRow) => row.invoice_reference,
  noun: "invoice",
};

/** Every invoice with what is owed, or only those of one customer. */
export function InvoiceList({
  customerId,
  action,
  onChanged,
}: {
  customerId?: string | undefined;
  /** Shown when there are none yet. */
  action?: ReactNode;
  /** Something here changed, which can change what is owed. */
  onChanged?: () => void;
}) {
  const list = useList<InvoiceRow>("invoices", {
    filters: FILTERS,
    ...(customerId && { fixed: { customerId } }),
  });
  // The tabs and the figures are of the same invoices as the other filters.
  const query = list.narrowing(STATUS_FILTERS);
  const key = JSON.stringify(query);
  const counts = useResource(`invoice-counts?${key}`, (signal) =>
    getInvoiceCounts(query, signal)
  );
  // A customer's page has what they owe above the tabs.
  const totals = useResource(
    customerId ? null : `invoice-totals?${key}`,
    (signal) => getInvoiceTotals(query, signal)
  );
  const refresh = () => {
    list.reload();
    counts.reload();
    totals.reload();
    onChanged?.();
  };
  const confirm = useConfirm();
  const { manager, busy, items, dialogs, actOnAll, pdf } = useInvoiceActions({
    onChanged: refresh,
  });

  const count = counts.data;
  const status = list.filter("status");
  const tab = (value: keyof NonNullable<typeof count>, label: string) => ({
    value: value === "all" ? "" : value,
    label,
    count: count?.[value],
  });

  return (
    <>
      {totals.data && totals.data.length > 0 && <Owed totals={totals.data} />}
      <DocumentList
        path="invoices"
        noun="invoices"
        list={list}
        tabs={[
          tab("all", "All"),
          tab("draft", "Draft"),
          tab("sent", "Sent"),
          tab("partial", "Partially paid"),
          tab("overdue", "Overdue"),
          tab("paid", "Paid"),
          ...(count?.canceled || status === "canceled"
            ? [tab("canceled", "Cancelled")]
            : []),
        ]}
        columns={[
          {
            key: "number",
            header: "Invoice",
            cell: ({ invoice_reference }) => (
              <span className="whitespace-nowrap">{invoice_reference}</span>
            ),
          },
          ...(customerId
            ? []
            : [
                {
                  key: "customer",
                  header: "Customer",
                  cell: ({ customer_name }: InvoiceRow) => (
                    <span className="min-w-0 break-words">{customer_name}</span>
                  ),
                },
              ]),
          {
            key: "date",
            header: "Date",
            cell: ({ transaction_date }) => (
              <DateText value={transaction_date} />
            ),
          },
          {
            key: "due",
            header: "Due",
            cell: ({ due_date, status: now }) => (
              <span className="max-md:text-end">
                <DateText value={due_date} />
                {now !== "paid" && now !== "canceled" && now !== "draft" && (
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
            cell: ({ balance_due, currency, status: now }) =>
              now === "canceled" || now === "draft" ? (
                "—"
              ) : isNegative(balance_due) ? (
                <span className="text-ok">
                  <Money
                    amount={subtractAmounts("0", balance_due)}
                    currency={currency}
                  />{" "}
                  credit
                </span>
              ) : (
                <Money
                  amount={balance_due}
                  currency={currency}
                  className="text-head"
                />
              ),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status: now, email_status }) => (
              <span className="flex flex-wrap gap-1.5 max-md:justify-end">
                <StatusBadge
                  kind="invoice"
                  status={now as StatusOf<"invoice">}
                />
                {email_status === "failed" && (
                  <Badge tone="bad">Email failed</Badge>
                )}
              </span>
            ),
          },
        ]}
        rowName={WORDS.name}
        flagged={({ status: now }) => now === "overdue"}
        actions={(invoice) => (
          <ActionMenu
            label={`Actions for ${invoice.invoice_reference}`}
            items={items(invoice)}
          />
        )}
        bulk={(rows, clear) => {
          const drafts = rows.filter(
            (row) => invoiceAllows(row, manager).markSent
          );
          const run = async (done: Promise<void>) => {
            await done;
            clear();
            refresh();
          };
          const removeAll = async () => {
            const yes = await confirm({
              title: `Delete ${plural(drafts.length, "draft invoice")}?`,
              body: "They are removed for good.",
              confirmLabel: "Delete",
              danger: true,
            });
            if (!yes) return;
            await run(
              actOnAll(drafts, ({ id }) => deleteInvoice(id), {
                ...WORDS,
                done: "deleted",
              })
            );
          };
          return (
            <>
              <Button
                size="sm"
                icon={Download}
                disabled={Boolean(busy)}
                onClick={() =>
                  void actOnAll(rows, pdf, { ...WORDS, done: "downloaded" })
                }
              >
                PDFs
              </Button>
              <Button
                size="sm"
                icon={SendHorizontal}
                disabled={Boolean(busy) || drafts.length === 0}
                onClick={() =>
                  void run(
                    actOnAll(drafts, ({ id }) => markInvoiceSent(id), {
                      ...WORDS,
                      done: "marked as sent",
                    })
                  )
                }
              >
                Mark {drafts.length || ""} as sent
              </Button>
              {manager && (
                <Button
                  size="sm"
                  variant="danger"
                  icon={Trash2}
                  disabled={Boolean(busy) || drafts.length === 0}
                  onClick={() => void removeAll()}
                >
                  Delete {plural(drafts.length, "draft")}
                </Button>
              )}
            </>
          );
        }}
        empty={{
          title: "No invoices yet",
          message: customerId
            ? "Invoices for this customer show here."
            : "Write the first one, or make one from an accepted quote.",
          action,
        }}
      />
      {dialogs}
    </>
  );
}

/** What customers owe, per currency. Their credit is never taken off it. */
function Owed({ totals }: { totals: readonly InvoiceTotals[] }) {
  const overdue = countOf(totals, "overdue_count");
  const credit = amountsOf(totals, "credit");
  return (
    <FigureStrip
      label="What customers owe"
      figures={[
        {
          label: "To be paid",
          value: <MoneyList amounts={amountsOf(totals, "outstanding")} />,
          note: plural(countOf(totals, "outstanding_count"), "invoice"),
        },
        {
          label: "Overdue",
          value: <MoneyList amounts={amountsOf(totals, "overdue")} />,
          note: plural(overdue, "invoice"),
          tone: overdue ? "bad" : undefined,
        },
        {
          label: "Drafts",
          value: <MoneyList amounts={amountsOf(totals, "draft")} />,
          note: plural(countOf(totals, "draft_count"), "invoice"),
        },
        ...(credit.length
          ? [
              {
                label: "Customer credit",
                value: <MoneyList amounts={credit} />,
                note: "Paid above what was owed",
              },
            ]
          : []),
      ]}
    />
  );
}
