import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { DataTable } from "@/components/ui/DataTable";
import { DateText, DueText, Money } from "@/components/ui/Figures";
import { EmptyState, ResourceView } from "@/components/ui/States";
import type { Resource } from "@/hooks/useResource";

const SHOWN = 10;

export interface UnpaidDocument {
  id: string;
  reference: string;
  /** Below the reference, such as what an expense was for. */
  note?: string | null | undefined;
  dueDate: string;
  balance: string;
  currency: string;
  overdue: boolean;
  status: ReactNode;
}

/** What is still to be paid on invoices or expenses, the earliest due first. */
export function UnpaidDocuments({
  title,
  header,
  documents,
  page,
  nothing,
  more,
}: {
  /** "Unpaid invoices". */
  title: string;
  /** "Invoice". */
  header: string;
  documents: Resource<UnpaidDocument[]>;
  page: (id: string) => string;
  /** Said when there are none. */
  nothing: string;
  /** Where the rest of them are. */
  more: { to: string; label: string };
}) {
  return (
    <section aria-labelledby="unpaid" className="min-w-0">
      <h2 id="unpaid" className="mb-2.5">
        {title}
      </h2>
      <ResourceView resource={documents}>
        {(unpaid) =>
          unpaid.length === 0 ? (
            <div className="rounded-card bg-surface shadow-card">
              <EmptyState title="Nothing to be paid" message={nothing} />
            </div>
          ) : (
            <>
              <DataTable
                label={title}
                rows={unpaid.slice(0, SHOWN)}
                rowKey={({ id }) => id}
                rowLink={({ id }) => page(id)}
                flagged={({ overdue }) => overdue}
                columns={[
                  {
                    key: "number",
                    header,
                    cell: ({ reference, note }) => (
                      <span className="min-w-0 break-words">
                        {reference}
                        {note && (
                          <span className="block text-xs font-normal text-muted">
                            {note}
                          </span>
                        )}
                      </span>
                    ),
                  },
                  {
                    key: "due",
                    header: "Due",
                    cell: ({ dueDate }) => (
                      <span className="max-md:text-end">
                        <DateText value={dueDate} />
                        <span className="block">
                          <DueText date={dueDate} />
                        </span>
                      </span>
                    ),
                  },
                  {
                    key: "balance",
                    header: "Balance",
                    align: "end",
                    cell: ({ balance, currency }) => (
                      <Money amount={balance} currency={currency} />
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    cell: ({ status }) => status,
                  },
                ]}
              />
              {unpaid.length > SHOWN && (
                <Link
                  to={more.to}
                  className="mt-2.5 inline-block text-sm text-accent hover:underline"
                >
                  {more.label}
                </Link>
              )}
            </>
          )
        }
      </ResourceView>
    </section>
  );
}
