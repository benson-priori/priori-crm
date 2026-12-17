import { ChevronRight } from "lucide-react";
import { Fragment, type ReactNode } from "react";

import { Change, type Good } from "@/components/ui/Change";
import { AmountText } from "@/components/ui/Figures";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/formats";
import type { ReportPeriod, StatementFigure } from "@/services/reports";

export type StatementRow =
  | { kind: "heading"; label: string }
  /** Below a heading without any lines. */
  | { kind: "none"; label: string }
  | {
      kind: "line";
      key: string;
      label: string;
      figure: StatementFigure;
      /** Its transactions. Without any there is nothing to open. */
      count: number;
      good: Good;
    }
  | {
      kind: "total" | "result" | "final";
      label: string;
      figure: StatementFigure;
      good: Good;
      note?: string | undefined;
    };

const LOOKS = {
  total: "border-t border-line-2 font-semibold text-head",
  result: "border-y border-line-2 bg-band font-semibold text-head",
  final: "bg-plum-800 font-semibold text-white",
} as const;

const LABEL = "px-4 py-2.5 text-start font-[inherit]";
const VALUE = "px-4 py-2.5 text-end align-top";
/** Not on a phone, where the change is below the amount instead. */
const WIDE = "max-md:hidden";

/**
 * A financial statement: sections of lines with their totals, beside the
 * comparison period. A line opens to show its transactions, one at a time.
 */
export function StatementTable({
  label,
  period,
  currency,
  rows,
  open,
  onOpen,
  transactions,
}: {
  label: string;
  period: ReportPeriod;
  currency: string;
  rows: readonly StatementRow[];
  /** The key of the open line. */
  open: string | undefined;
  onOpen: (key: string | undefined) => void;
  transactions: (key: string) => ReactNode;
}) {
  const compared = period.comparison !== "none";
  const columns = compared ? 4 : 2;

  const values = (figure: StatementFigure, good: Good, final = false) => {
    const change = (
      <Change
        amount={figure.amount}
        previous={figure.previous_amount}
        percent={figure.change_percent}
        good={good}
        onDark={final}
      />
    );
    return (
      <>
        <td className={VALUE}>
          <AmountText amount={figure.amount} />
          {compared && <span className="block text-xs md:hidden">{change}</span>}
        </td>
        {compared && (
          <>
            <td className={cn(VALUE, WIDE, !final && "text-muted")}>
              <AmountText amount={figure.previous_amount ?? "0"} />
            </td>
            <td className={cn(VALUE, WIDE, "text-xs")}>{change}</td>
          </>
        )}
      </>
    );
  };

  return (
    <div className="overflow-hidden rounded-card bg-surface shadow-card">
      <table aria-label={label} className="w-full border-collapse text-sm">
        <thead className="border-b border-line bg-band text-2xs text-muted uppercase">
          <tr>
            <th scope="col" className="px-4 py-2.5 text-start">
              {currency}
            </th>
            <th scope="col" className="px-4 py-2.5 text-end">
              {period.label}
            </th>
            {compared && (
              <>
                <th scope="col" className={cn("px-4 py-2.5 text-end", WIDE)}>
                  {period.compare_label}
                </th>
                <th scope="col" className={cn("w-28 px-4 py-2.5 text-end", WIDE)}>
                  Change
                </th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            if (row.kind === "heading") {
              return (
                <tr key={`heading/${row.label}`}>
                  <th
                    scope="colgroup"
                    colSpan={columns}
                    className="px-4 pt-5 pb-1.5 text-start font-heading font-semibold text-head"
                  >
                    {row.label}
                  </th>
                </tr>
              );
            }
            if (row.kind === "none") {
              return (
                <tr key={`none/${row.label}`}>
                  <td colSpan={columns} className="px-4 py-2.5 text-muted">
                    {row.label}
                  </td>
                </tr>
              );
            }
            if (row.kind !== "line") {
              return (
                <tr key={`total/${row.label}`} className={LOOKS[row.kind]}>
                  <th scope="row" className={LABEL}>
                    {row.label}
                    {row.note && (
                      <span
                        className={cn(
                          "ms-2 text-xs font-normal whitespace-nowrap",
                          row.kind === "final" ? "text-plum-text" : "text-muted"
                        )}
                      >
                        {row.note}
                      </span>
                    )}
                  </th>
                  {values(row.figure, row.good, row.kind === "final")}
                </tr>
              );
            }
            const { key, count, figure, good } = row;
            const isOpen = key === open && count > 0;
            return (
              <Fragment key={key}>
                <tr
                  className={cn(
                    "border-t border-line",
                    count > 0 && "relative hover:bg-hover",
                    isOpen && "bg-hover"
                  )}
                >
                  <th scope="row" className={cn(LABEL, "text-text")}>
                    {count > 0 ? (
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => onOpen(isOpen ? undefined : key)}
                        className="flex items-start gap-1.5 text-start break-words after:absolute after:inset-0"
                      >
                        <ChevronRight
                          size={14}
                          aria-hidden
                          className={cn(
                            "mt-0.5 shrink-0 text-muted transition-transform",
                            isOpen && "rotate-90"
                          )}
                        />
                        <span>
                          {row.label}
                          <span className="figures ms-1.5 text-xs text-muted">
                            {formatNumber(count)}
                            <span className="sr-only"> transactions</span>
                          </span>
                        </span>
                      </button>
                    ) : (
                      <span className="block ps-5 break-words">{row.label}</span>
                    )}
                  </th>
                  {values(figure, good)}
                </tr>
                {isOpen && (
                  <tr>
                    <td colSpan={columns} className="bg-row p-0">
                      {transactions(key)}
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
