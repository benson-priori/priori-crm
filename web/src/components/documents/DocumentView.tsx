/** A saved document, as its page shows it. */
import { Check } from "lucide-react";
import type { ReactNode } from "react";

import { TotalsBlock } from "@/components/documents/TotalsBlock";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { DateText, Money } from "@/components/ui/Figures";
import { Card } from "@/components/ui/Page";
import { cn } from "@/lib/cn";
import { taxLabel } from "@/lib/documents/tax";
import { plainDecimal } from "@/lib/numbers";
import { toPercent } from "@/lib/settings/changes";

interface ViewedLine {
  id: string;
  item_name: string;
  description: string;
  quantity: string;
  unit_price: string;
  tax_type: string;
  line_total: string;
}

interface ViewedDocument<Line> {
  currency: string;
  subtotal: string;
  discount_value: string;
  tax_total: string;
  total_due: string;
  vat_enabled: boolean;
  vat_rate?: string | null;
  notes?: string | null;
  terms_and_conditions?: string | null;
  line_items?: readonly Line[];
}

export function DocumentView<Line extends ViewedLine>({
  document,
  details,
  progress = [],
}: {
  document: ViewedDocument<Line>;
  /** More about each line, after its quantity, such as how much arrived. */
  progress?: readonly Column<Line>[];
  /** Who it is for and its dates, above the lines. */
  details: ReactNode;
}) {
  const { currency, notes, terms_and_conditions: terms } = document;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card>{details}</Card>
      <DataTable
        label="Items"
        rows={document.line_items ?? []}
        rowKey={({ id }) => id}
        columns={[
          {
            key: "item",
            header: "Item",
            cell: (line) => (
              <span className="break-words">
                {line.item_name}
                {line.description && (
                  <span className="block text-xs font-normal whitespace-pre-line text-muted">
                    {line.description}
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "quantity",
            header: "Quantity",
            align: "end",
            cell: (line) => plainDecimal(line.quantity),
          },
          ...progress,
          {
            key: "price",
            header: "Price",
            align: "end",
            cell: (line) => (
              <Money amount={line.unit_price} currency={currency} />
            ),
          },
          {
            key: "tax",
            header: "Tax",
            cell: (line) =>
              document.vat_enabled && document.vat_rate
                ? `VAT ${plainDecimal(toPercent(document.vat_rate))}%`
                : taxLabel(line.tax_type),
          },
          {
            key: "amount",
            header: "Amount",
            align: "end",
            cell: (line) => (
              <Money amount={line.line_total} currency={currency} />
            ),
          },
        ]}
      />
      <Card>
        <div className="grid gap-6 sm:grid-cols-2">
          {Boolean(notes) || Boolean(terms) ? (
            <div className="flex min-w-0 flex-col gap-4 text-sm max-sm:order-last">
              {notes && <LongText title="Notes" text={notes} />}
              {terms && <LongText title="Terms and conditions" text={terms} />}
            </div>
          ) : null}
          <div className="sm:col-start-2">
            <TotalsBlock currency={currency} totals={document} />
          </div>
        </div>
      </Card>
    </div>
  );
}

function LongText({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <h3>{title}</h3>
      <p className="mt-1 break-words whitespace-pre-line text-muted">{text}</p>
    </div>
  );
}

/** Where a document is on its way, such as Draft, Sent, Paid. */
export function StatusSteps({
  steps,
  done,
}: {
  steps: readonly string[];
  /** How many of them are behind it, the current one included. */
  done: number;
}) {
  return (
    <ol
      aria-label="Progress"
      className="mb-4 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-xs"
    >
      {steps.map((step, index) => {
        const reached = index < done;
        return (
          <li
            key={step}
            aria-current={index === done - 1 ? "step" : undefined}
            className={cn(
              "flex items-center gap-2",
              reached ? "font-medium text-head" : "text-muted"
            )}
          >
            {index > 0 && (
              <span
                aria-hidden
                className={cn(
                  "h-px w-8 max-sm:hidden",
                  reached ? "bg-accent" : "bg-line-3"
                )}
              />
            )}
            <span
              aria-hidden
              className={cn(
                "grid size-4.5 place-items-center rounded-full",
                reached ? "bg-accent text-white" : "border border-line-3"
              )}
            >
              {reached && <Check size={11} />}
            </span>
            {step}
            <span className="sr-only">
              {reached ? " (done)" : " (not yet)"}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** What happened to a record, newest last. Entries without a date are left out. */
export function Timeline({
  events,
}: {
  events: readonly { label: string; at: string | null | undefined }[];
}) {
  return (
    <ul className="flex flex-col gap-2.5 text-sm">
      {events.map(
        ({ label, at }) =>
          at && (
            <li key={label} className="flex justify-between gap-4">
              <span className="text-head">{label}</span>
              <span className="text-end text-xs text-muted">
                <DateText value={at} time />
              </span>
            </li>
          )
      )}
    </ul>
  );
}
