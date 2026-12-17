import type { ReactNode } from "react";

import { BarChart } from "@/components/reports/BarChart";
import { LineTransactions } from "@/components/reports/LineTransactions";
import { ReportFrame } from "@/components/reports/ReportFrame";
import { SettingNote } from "@/components/reports/SettingNote";
import { StatementTable } from "@/components/reports/StatementTable";
import { Change, type Good } from "@/components/ui/Change";
import { FigureStrip } from "@/components/ui/Facts";
import { DateText, Money } from "@/components/ui/Figures";
import { usePageLink } from "@/hooks/usePageLink";
import { useReport, type Report } from "@/hooks/useReport";
import { isNegative, isZero } from "@/lib/numbers";
import { methodLabel } from "@/lib/payments";
import { lineOf, statementLines } from "@/lib/reports/statement";
import { SECTIONS } from "@/lib/sections";
import type { Cashflow, CashTransaction } from "@/services/reports";

/** The money that came in and went out, when it was paid. */
export default function CashflowPage() {
  const report = useReport<Cashflow>("statements/cashflow");
  return (
    <ReportFrame
      report={report}
      title={SECTIONS.cashflow.label}
      description="Payments received and made, and the cash that is left"
    >
      {(data) => <Body report={report} data={data} />}
    </ReportFrame>
  );
}

function Body({
  report,
  data,
}: {
  report: Report<Cashflow>;
  data: Cashflow;
}) {
  const link = usePageLink();
  const { currency, period, opening_cash, closing_cash } = data;
  const { cash_in, cash_out, net_cashflow } = data;
  const figure = (
    label: string,
    of: typeof closing_cash,
    good: Good,
    note?: ReactNode
  ) => ({
    label,
    value: <Money amount={of.amount} currency={currency} />,
    note: (
      <>
        {note}{" "}
        <Change
          amount={of.amount}
          previous={of.previous_amount}
          percent={of.change_percent}
          good={good}
        />
      </>
    ),
    tone: isNegative(of.amount) ? ("bad" as const) : undefined,
  });

  return (
    <>
      <FigureStrip
        label="Cashflow"
        figures={[
          figure("Opening cash", opening_cash, "neither"),
          {
            ...figure("Cash in", cash_in.total, "up"),
            to: link(SECTIONS.payments, report.days),
          },
          figure("Cash out", cash_out.total, "down"),
          figure("Net cashflow", net_cashflow, "up"),
          figure(
            "Closing cash",
            closing_cash,
            "up",
            <>
              On <DateText value={period.date_to} />
            </>
          ),
        ]}
      />
      <BarChart
        title="Cash movement"
        currency={currency}
        granularity={data.granularity}
        series={[
          { label: "Cash in", colour: "in" },
          { label: "Cash out", colour: "out" },
        ]}
        buckets={data.buckets.map((bucket) => ({
          from: bucket.bucket_start,
          to: bucket.bucket_end,
          amounts: [bucket.cash_in, bucket.cash_out],
        }))}
      />
      <StatementTable
        label="Cashflow"
        period={period}
        currency={currency}
        open={report.filter("open")}
        onOpen={(open) => report.setFilters({ open })}
        transactions={(key) => {
          const { group: direction, line: group } = lineOf(key);
          return (
            <LineTransactions<CashTransaction>
              key={key}
              path={report.path}
              query={{ ...report.exact, direction, group }}
              paidOut={direction === "out"}
              detail={(row) =>
                [
                  direction === "out" && row.party_name,
                  row.document_reference,
                  methodLabel(row.payment_method),
                ]
                  .filter(Boolean)
                  .join(" · ")
              }
            />
          );
        }}
        rows={[
          {
            kind: "result",
            label: "Opening cash",
            figure: opening_cash,
            good: "neither",
          },
          ...statementLines("Cash in", "in", cash_in, "up"),
          {
            kind: "total",
            label: "Total cash in",
            figure: cash_in.total,
            good: "up",
          },
          ...statementLines("Cash out", "out", cash_out, "down"),
          {
            kind: "total",
            label: "Total cash out",
            figure: cash_out.total,
            good: "down",
          },
          {
            kind: "result",
            label: "Net cashflow",
            figure: net_cashflow,
            good: "up",
          },
          {
            kind: "final",
            label: "Closing cash",
            figure: closing_cash,
            good: "up",
          },
        ]}
      />
      <SettingNote>
        Counted when paid.{" "}
        {isZero(data.starting_cash) ? (
          "No starting cash is set for this currency."
        ) : (
          <>
            Opening cash includes the starting cash of{" "}
            <Money amount={data.starting_cash} currency={currency} />.
          </>
        )}
      </SettingNote>
    </>
  );
}
