import { Check, Download, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { DocumentList } from "@/components/documents/DocumentList";
import { Badge, StatusBadge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { useList } from "@/hooks/useList";
import { quoteAllows, useQuoteActions } from "@/hooks/useQuoteActions";
import { useResource } from "@/hooks/useResource";
import { amountsOf, countOf } from "@/lib/documents/totals";
import { DOCUMENT_FILTERS } from "@/lib/filters";
import { plural } from "@/lib/formats";
import type { StatusOf } from "@/lib/statuses";
import { useConfirm } from "@/providers/feedback-context";
import {
  acceptQuote,
  deleteQuote,
  getQuoteCounts,
  getQuoteTotals,
  type QuoteRow,
} from "@/services/quotes";

const WORDS = { name: (row: QuoteRow) => row.quote_reference, noun: "quote" };

/** Every quote, or only those of one customer. */
export function QuoteList({
  customerId,
  action,
}: {
  customerId?: string | undefined;
  /** Shown when there are none yet. */
  action?: ReactNode;
}) {
  const list = useList<QuoteRow>("quotes", {
    filters: DOCUMENT_FILTERS,
    ...(customerId && { fixed: { customerId } }),
  });
  const counts = useResource(`quote-counts/${customerId ?? ""}`, (signal) =>
    getQuoteCounts(customerId, signal)
  );
  const totals = useResource(
    customerId ? null : "quote-totals",
    getQuoteTotals
  );
  const refresh = () => {
    list.reload();
    counts.reload();
    totals.reload();
  };
  const confirm = useConfirm();
  const { manager, invoices, busy, items, dialogs, actOnAll, pdf } =
    useQuoteActions({ onChanged: refresh });

  const tab = (
    value: keyof NonNullable<typeof counts.data>,
    label: string
  ) => ({
    value: value === "all" ? "" : value,
    label,
    count: counts.data?.[value],
  });
  const figure = (
    of: "draft" | "sent" | "approved" | "invoiced",
    label: string
  ) => ({
    label,
    value: <MoneyList amounts={amountsOf(totals.data ?? [], of)} />,
    note: plural(countOf(totals.data ?? [], `${of}_count`), "quote"),
  });

  return (
    <>
      {totals.data && totals.data.length > 0 && (
        <FigureStrip
          label="What was quoted"
          figures={[
            figure("draft", "Drafts"),
            figure("sent", "Waiting for an answer"),
            figure("approved", "Accepted, to invoice"),
            figure("invoiced", "Invoiced"),
          ]}
        />
      )}
      <DocumentList
        path="quotes"
        noun="quotes"
        list={list}
        party={customerId ? { customerId } : undefined}
        tabs={[
          tab("all", "All"),
          tab("draft", "Draft"),
          tab("sent", "Sent"),
          tab("approved", "Accepted"),
          tab("invoiced", "Invoiced"),
          tab("expired", "Expired"),
        ]}
        columns={[
          {
            key: "number",
            header: "Quote",
            cell: ({ quote_reference }) => (
              <span className="whitespace-nowrap">{quote_reference}</span>
            ),
          },
          ...(customerId
            ? []
            : [
                {
                  key: "customer",
                  header: "Customer",
                  cell: ({ customer_name }: QuoteRow) => (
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
            key: "valid",
            header: "Valid until",
            cell: ({ due_date, status }) => (
              <span className="max-md:text-end">
                <DateText value={due_date} />
                {status === "sent" && (
                  <span className="block">
                    <DueText date={due_date} />
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "amount",
            header: "Amount",
            align: "end",
            cell: ({ total_due, currency }) => (
              <Money
                amount={total_due}
                currency={currency}
                className="text-head"
              />
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: ({ status, email_status }) => (
              <span className="flex flex-wrap gap-1.5 max-md:justify-end">
                <StatusBadge
                  kind="quote"
                  status={status as StatusOf<"quote">}
                />
                {email_status === "failed" && (
                  <Badge tone="bad">Email failed</Badge>
                )}
              </span>
            ),
          },
        ]}
        rowName={WORDS.name}
        actions={(quote) => (
          <ActionMenu
            label={`Actions for ${quote.quote_reference}`}
            items={items(quote)}
          />
        )}
        bulk={(rows, clear) => {
          const can = (what: "accept" | "remove") =>
            rows.filter((row) => quoteAllows(row, manager, invoices)[what]);
          const waiting = can("accept");
          const drafts = can("remove");
          const run = async (done: Promise<void>) => {
            await done;
            clear();
            refresh();
          };
          const removeAll = async () => {
            const yes = await confirm({
              title: `Delete ${plural(drafts.length, "draft quote")}?`,
              body: "They were never sent. They are removed for good.",
              confirmLabel: "Delete",
              danger: true,
            });
            if (!yes) return;
            await run(
              actOnAll(drafts, ({ id }) => deleteQuote(id), {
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
              {manager && (
                <Button
                  size="sm"
                  icon={Check}
                  disabled={Boolean(busy) || waiting.length === 0}
                  onClick={() =>
                    void run(
                      actOnAll(waiting, ({ id }) => acceptQuote(id), {
                        ...WORDS,
                        done: "accepted",
                      })
                    )
                  }
                >
                  Mark {waiting.length || ""} as accepted
                </Button>
              )}
              <Button
                size="sm"
                variant="danger"
                icon={Trash2}
                disabled={Boolean(busy) || drafts.length === 0}
                onClick={() => void removeAll()}
              >
                Delete {plural(drafts.length, "draft")}
              </Button>
            </>
          );
        }}
        empty={{
          title: "No quotes yet",
          message: customerId
            ? "Quotes for this customer show here."
            : "Write one, send it, and turn it into an invoice once it is accepted.",
          action,
        }}
      />
      {dialogs}
    </>
  );
}
