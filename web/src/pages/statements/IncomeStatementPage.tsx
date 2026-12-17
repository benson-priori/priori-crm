import { LineTransactions } from "@/components/reports/LineTransactions";
import { ReportFrame } from "@/components/reports/ReportFrame";
import { SettingNote } from "@/components/reports/SettingNote";
import { StatementTable } from "@/components/reports/StatementTable";
import { Change } from "@/components/ui/Change";
import { FigureStrip } from "@/components/ui/Facts";
import { Money } from "@/components/ui/Figures";
import { useReport, type Report } from "@/hooks/useReport";
import { isNegative } from "@/lib/numbers";
import { lineOf, marginText, statementLines } from "@/lib/reports/statement";
import { SECTIONS } from "@/lib/sections";
import type { IncomeStatement, IncomeTransaction } from "@/services/reports";

/** Revenue less what it cost, when it was invoiced and billed. */
export default function IncomeStatementPage() {
  const report = useReport<IncomeStatement>("statements/income-statement");
  return (
    <ReportFrame
      report={report}
      title={SECTIONS.incomeStatement.label}
      description="What was earned and spent, excluding VAT"
    >
      {(data) => <Body report={report} data={data} />}
    </ReportFrame>
  );
}

function Body({
  report,
  data,
}: {
  report: Report<IncomeStatement>;
  data: IncomeStatement;
}) {
  const { currency, revenue, cost_of_sales, operating_expenses } = data;
  const { gross_profit, gross_margin, net_profit, net_margin } = data;
  const net = isNegative(net_profit.amount) ? "Net loss" : "Net profit";
  const figure = (
    label: string,
    of: typeof net_profit,
    good: "up" | "down",
    margin?: string
  ) => ({
    label,
    value: <Money amount={of.amount} currency={currency} />,
    note: (
      <>
        {margin}{" "}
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
        label="Income statement"
        figures={[
          figure("Revenue", revenue.total, "up"),
          figure("Cost of sales", cost_of_sales.total, "down"),
          figure("Gross profit", gross_profit, "up", marginText(gross_margin)),
          figure("Operating expenses", operating_expenses.total, "down"),
          figure(net, net_profit, "up", marginText(net_margin)),
        ]}
      />
      <StatementTable
        label="Income statement"
        period={data.period}
        currency={currency}
        open={report.filter("open")}
        onOpen={(open) => report.setFilters({ open })}
        transactions={(key) => {
          const { group: section, line } = lineOf(key);
          return (
            <LineTransactions<IncomeTransaction>
              key={key}
              path={report.path}
              query={{ ...report.exact, section, line }}
              detail={({ party_name }) => party_name}
            />
          );
        }}
        rows={[
          ...statementLines("Revenue", "revenue", revenue, "up"),
          {
            kind: "total",
            label: "Total revenue",
            figure: revenue.total,
            good: "up",
          },
          ...statementLines(
            "Cost of sales",
            "cost_of_sales",
            cost_of_sales,
            "down"
          ),
          {
            kind: "total",
            label: "Total cost of sales",
            figure: cost_of_sales.total,
            good: "down",
          },
          {
            kind: "result",
            label: "Gross profit",
            figure: gross_profit,
            good: "up",
            note: marginText(gross_margin),
          },
          ...statementLines(
            "Operating expenses",
            "operating_expenses",
            operating_expenses,
            "down"
          ),
          {
            kind: "total",
            label: "Total operating expenses",
            figure: operating_expenses.total,
            good: "down",
          },
          {
            kind: "final",
            label: net,
            figure: net_profit,
            good: "up",
            note: marginText(net_margin),
          },
        ]}
      />
      <SettingNote>
        Counted when invoiced or billed, excluding VAT. Cost of sales:{" "}
        {data.cost_of_sales_categories.join(", ") || "no category"}.
      </SettingNote>
    </>
  );
}
