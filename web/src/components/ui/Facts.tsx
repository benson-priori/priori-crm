/** Small facts: names with their values, and figures side by side. */
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { Money } from "@/components/ui/Figures";
import { cn } from "@/lib/cn";

/** Names and values below each other. Ones without a value are left out. */
export function Facts({
  facts,
}: {
  facts: readonly { label: string; value: ReactNode }[];
}) {
  return (
    <dl className="flex flex-col gap-2.5 text-sm">
      {facts
        .filter(
          ({ value }) =>
            value !== null &&
            value !== undefined &&
            value !== false &&
            value !== ""
        )
        .map(({ label, value }) => (
          <div key={label} className="flex justify-between gap-4">
            <dt className="shrink-0 text-muted">{label}</dt>
            <dd className="min-w-0 text-end break-words text-head">{value}</dd>
          </div>
        ))}
    </dl>
  );
}

const LOOKS = {
  revenue: "bg-revenue-bg text-revenue",
  expenses: "bg-expenses-bg text-expenses",
  profit: "bg-profit-bg text-profit",
  cash: "bg-cash-bg text-cash",
  receivables: "bg-receivables-bg text-receivables",
  payables: "bg-payables-bg text-payables",
} as const;

export interface Figure {
  label: string;
  value: ReactNode;
  /** A quieter line below the value. */
  note?: ReactNode;
  tone?: "bad" | "ok" | undefined;
  /** A small picture before the label, in its own colour. */
  icon?: LucideIcon;
  look?: keyof typeof LOOKS;
  /** What it adds up. The whole figure opens it. */
  to?: string | undefined;
}

/** The main figures of a page, in a row that wraps. */
export function FigureStrip({
  label,
  figures,
}: {
  label: string;
  figures: readonly Figure[];
}) {
  return (
    <dl
      aria-label={label}
      className="mb-4 grid grid-cols-2 gap-px overflow-hidden rounded-card bg-line shadow-card lg:flex"
    >
      {figures.map((figure) => (
        <div
          key={figure.label}
          className={cn(
            "relative min-w-0 grow bg-surface px-4.5 py-3.5 max-lg:last:odd:col-span-2 lg:basis-0",
            figure.to && "hover:bg-hover"
          )}
        >
          <dt className="flex items-center gap-2 text-xs text-muted">
            {figure.icon && (
              <span
                aria-hidden
                className={cn(
                  "grid size-6.5 shrink-0 place-items-center rounded-button",
                  figure.look && LOOKS[figure.look]
                )}
              >
                <figure.icon size={14} />
              </span>
            )}
            {figure.to ? (
              <Link
                to={figure.to}
                className="after:absolute after:inset-0 hover:text-accent"
              >
                {figure.label}
              </Link>
            ) : (
              figure.label
            )}
          </dt>
          <dd
            className={cn(
              "mt-1 font-heading text-lg font-semibold",
              figure.tone === "bad"
                ? "text-bad"
                : figure.tone === "ok"
                  ? "text-ok"
                  : "text-head"
            )}
          >
            {figure.value}
          </dd>
          {figure.note && (
            <dd className="mt-0.5 text-xs text-muted">{figure.note}</dd>
          )}
        </div>
      ))}
    </dl>
  );
}

/**
 * Amounts in several currencies, each on its own line. They are never added
 * together. A dash when there are none.
 */
export function MoneyList({
  amounts,
}: {
  amounts: readonly { currency: string; amount: string }[];
}) {
  if (amounts.length === 0) return <span className="text-muted">—</span>;
  return amounts.map(({ currency, amount }) => (
    <span key={currency} className="block">
      <Money amount={amount} currency={currency} />
    </span>
  ));
}
