import type { ReactNode } from "react";

import { PartyMenu } from "@/components/reports/PartyMenu";
import { DataTable } from "@/components/ui/DataTable";
import { AmountText } from "@/components/ui/Figures";
import { EmptyState } from "@/components/ui/States";
import { usePageLink } from "@/hooks/usePageLink";
import { isZero } from "@/lib/numbers";
import { SECTIONS } from "@/lib/sections";

/** What one customer or vendor did in a period, and owes or is owed. */
export interface Balance {
  id: string;
  name: string;
  charged: string;
  paid: string;
  outstanding: string;
  overdue: string;
  credit: string;
}

const SIDES = {
  customer: {
    header: "Customer",
    section: SECTIONS.customers,
    charged: "Invoiced",
    paid: "Collected",
  },
  vendor: {
    header: "Vendor",
    section: SECTIONS.vendors,
    charged: "Billed",
    paid: "Paid",
  },
} as const;

/** The customers or vendors of a report. A row opens what it is made of. */
export function BalancesTable({
  side,
  rows,
  totals,
  rowLink,
}: {
  side: keyof typeof SIDES;
  rows: readonly Balance[];
  totals: Omit<Balance, "id" | "name">;
  rowLink: (row: Balance) => string;
}) {
  const link = usePageLink();
  const { header, section, charged, paid } = SIDES[side];
  if (rows.length === 0) return <NoRows title={`No ${side}s in this period`} />;
  const amount = (key: keyof typeof totals, label: string, bad = false) => ({
    key,
    header: label,
    align: "end" as const,
    total: <AmountText amount={totals[key]} />,
    cell: (row: Balance) => (
      <span className={bad && !isZero(row[key]) ? "text-bad" : undefined}>
        <AmountText amount={row[key]} />
      </span>
    ),
  });
  return (
    <DataTable
      label={`${header} balances`}
      rows={rows}
      rowKey={({ id }) => id}
      rowLink={rowLink}
      flagged={({ overdue }) => !isZero(overdue)}
      columns={[
        {
          key: "name",
          header,
          cell: ({ name }) => <span className="break-words">{name}</span>,
        },
        amount("charged", charged),
        amount("paid", paid),
        amount("outstanding", "Outstanding"),
        amount("overdue", "Overdue", true),
        ...(isZero(totals.credit) ? [] : [amount("credit", "Credit")]),
      ]}
      {...(link(section) && {
        actions: ({ id, name }: Balance) => (
          <PartyMenu side={side} id={id} name={name} />
        ),
      })}
    />
  );
}

/** A table of a report without any rows. */
export function NoRows({
  title,
  message = "Try another period or currency.",
}: {
  title: string;
  message?: ReactNode;
}) {
  return (
    <div className="rounded-card bg-surface shadow-card">
      <EmptyState title={title} message={message} />
    </div>
  );
}
