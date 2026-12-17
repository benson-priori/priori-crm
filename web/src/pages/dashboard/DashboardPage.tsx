import {
  ArrowDownToLine,
  ArrowUpFromLine,
  Coins,
  Receipt,
  TrendingUp,
  Wallet,
} from "lucide-react";

import { Attention } from "@/components/dashboard/Attention";
import { PerformanceCard } from "@/components/dashboard/PerformanceCard";
import { QuickActions } from "@/components/dashboard/QuickActions";
import { Change, type Good } from "@/components/ui/Change";
import { CurrencySwitch } from "@/components/ui/CurrencySwitch";
import { FigureStrip, type Figure } from "@/components/ui/Facts";
import { DateText, Money } from "@/components/ui/Figures";
import { Options, Select } from "@/components/ui/Inputs";
import { PageHeader } from "@/components/ui/Page";
import { ResourceView } from "@/components/ui/States";
import { useKept } from "@/hooks/useKept";
import { usePageLink } from "@/hooks/usePageLink";
import { useReportChoice } from "@/hooks/useReportChoice";
import { useResource } from "@/hooks/useResource";
import { cn } from "@/lib/cn";
import { plural } from "@/lib/formats";
import { isNegative, isZero } from "@/lib/numbers";
import { pageAt } from "@/lib/query";
import { RANGES, type ReportRange } from "@/lib/reports/choice";
import { marginText } from "@/lib/reports/statement";
import { SECTIONS } from "@/lib/sections";
import { COUNTED, UNPAID } from "@/lib/statuses";
import { useOrganisation } from "@/providers/organisation-context";
import { getDashboard, type Dashboard } from "@/services/dashboard";

const PERIODS = RANGES.filter(({ value }) => value !== "custom");

/** How the organisation is doing, and what needs someone today. */
export default function DashboardPage() {
  const { context } = useOrganisation();
  const { choice, choose, carried } = useReportChoice();
  // Custom dates are for the reports.
  const range = choice.range === "custom" ? "this_year" : choice.range;
  const query = { range, currency: choice.currency };
  const loaded = useResource(`dashboard?${JSON.stringify(query)}`, (signal) =>
    getDashboard(query, signal)
  );
  const shown = useKept(loaded.data, "dashboard");
  return (
    <>
      <PageHeader
        title={SECTIONS.dashboard.label}
        description={[context.organisation.name, shown?.period.label]
          .filter(Boolean)
          .join(" · ")}
        actions={<QuickActions onSaved={loaded.reload} />}
      />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <Select
          aria-label="Period"
          className="max-md:grow"
          value={range}
          onChange={({ target: { value } }) =>
            choose({ range: value as ReportRange })
          }
        >
          <Options options={PERIODS} />
        </Select>
        <CurrencySwitch
          value={choice.currency}
          onChange={(currency) => choose({ currency })}
        />
      </div>
      {shown && !loaded.error ? (
        <div
          aria-busy={!loaded.data}
          className={cn("transition-opacity", !loaded.data && "opacity-60")}
        >
          <Body data={shown} carried={carried} />
        </div>
      ) : (
        <div className="rounded-card bg-surface shadow-card">
          <ResourceView resource={loaded}>{() => null}</ResourceView>
        </div>
      )}
    </>
  );
}

function Body({
  data,
  carried,
}: {
  data: Dashboard;
  /** The period and currency, in the address of a report. */
  carried: Record<string, string>;
}) {
  const link = usePageLink();
  const { currency, as_of, period, financials, receivables, payables } = data;
  const days = {
    dateFrom: period.date_from,
    dateTo: period.date_to,
    currency,
  };
  const today = { currency, dateTo: as_of };
  const invoices = link(SECTIONS.invoices);
  const expenses = link(SECTIONS.expenses);

  const figure = (
    label: string,
    of: typeof receivables | Omit<typeof receivables, "overdue" | "open_count">,
    good: Good,
    rest: Partial<Figure>
  ): Figure => ({
    label,
    value: <Money amount={of.amount} currency={currency} />,
    tone: isNegative(of.amount) ? "bad" : undefined,
    ...rest,
    note: (
      <>
        <Change
          amount={of.amount}
          previous={of.previous_amount}
          percent={of.change_percent}
          good={good}
        />{" "}
        {rest.note}
      </>
    ),
  });
  /** How much of what is owed is late, or else how many documents it is. */
  const owed = ({ overdue, open_count }: typeof receivables, noun: string) =>
    isZero(overdue) ? (
      plural(open_count, noun)
    ) : (
      <span className="text-bad">
        <Money amount={overdue} currency={currency} /> overdue
      </span>
    );

  const figures: Figure[] = [
    ...(financials
      ? [
          figure("Revenue", financials.revenue, "up", {
            icon: TrendingUp,
            look: "revenue",
            note: "Excluding VAT",
            to: link(SECTIONS.incomeStatement, carried),
          }),
          figure("Expenses", financials.expenses, "down", {
            icon: Receipt,
            look: "expenses",
            note: "Excluding VAT",
            to: link(SECTIONS.expenses, {
              ...days,
              statuses: COUNTED.expense,
            }),
          }),
          figure(
            isNegative(financials.net_profit.amount)
              ? "Net loss"
              : "Net profit",
            financials.net_profit,
            "up",
            {
              icon: Coins,
              look: "profit",
              note: marginText(financials.net_margin) ?? "No revenue",
              to: link(SECTIONS.incomeStatement, carried),
            }
          ),
          figure("Cash balance", financials.cash_balance, "up", {
            icon: Wallet,
            look: "cash",
            note: (
              <>
                On <DateText value={period.date_to} />
              </>
            ),
            to: link(SECTIONS.cashflow, carried),
          }),
        ]
      : []),
    ...(invoices
      ? [
          figure("Receivables", receivables, "down", {
            icon: ArrowDownToLine,
            look: "receivables",
            note: owed(receivables, "open invoice"),
            to: link(SECTIONS.invoices, {
              ...today,
              statuses: UNPAID.invoice,
            }),
          }),
        ]
      : []),
    ...(expenses
      ? [
          figure("Payables", payables, "neither", {
            icon: ArrowUpFromLine,
            look: "payables",
            note: owed(payables, "unpaid expense"),
            to: link(SECTIONS.expenses, {
              ...today,
              statuses: UNPAID.expense,
            }),
          }),
        ]
      : []),
  ];

  const salesReport = financials && link(SECTIONS.salesReport, carried);
  const purchasesReport = financials && link(SECTIONS.purchasesReport, carried);
  return (
    <>
      <FigureStrip label="Key figures" figures={figures} />
      {period.compare_label && figures.length > 0 && (
        <p className="-mt-2 mb-4 px-0.5 text-xs text-muted">
          Changes compare with {period.compare_label}. What is owed is as of
          today.
        </p>
      )}
      <Attention attention={data.attention} currency={currency} />
      <div className="grid gap-4 lg:grid-cols-2">
        {invoices && (
          <PerformanceCard
            title="Sales and receivables"
            period={period.label}
            currency={currency}
            to={
              salesReport ||
              pageAt(SECTIONS.invoices.path, {
                ...days,
                statuses: COUNTED.invoice,
              })
            }
            opens={salesReport ? "Sales report" : "Invoices"}
            bars={[
              financials && {
                label: "Revenue achieved",
                of: financials.revenue_achieved,
                against: "in the period before",
                nothing: "There is nothing to compare with",
                tone: (percent) => (percent >= 100 ? "ok" : "accent"),
              },
              {
                label: "Collection performance",
                of: data.collection_performance,
                against: "invoiced",
                nothing: "No invoices in this period",
                tone: (percent) =>
                  percent >= 80 ? "ok" : percent >= 50 ? "warn" : "bad",
              },
            ]}
          />
        )}
        {expenses && (
          <PerformanceCard
            title="Purchases and payables"
            period={period.label}
            currency={currency}
            to={
              purchasesReport ||
              pageAt(SECTIONS.expenses.path, {
                ...days,
                statuses: COUNTED.expense,
              })
            }
            opens={purchasesReport ? "Purchases report" : "Expenses"}
            bars={[
              financials && {
                label: "Expense utilisation",
                of: financials.expense_utilisation,
                against: "revenue",
                nothing: "There is no revenue to measure against",
                tone: (percent) =>
                  percent > 100 ? "bad" : percent > 80 ? "warn" : "accent",
              },
              {
                label: "Bills paid",
                of: data.bills_paid,
                against: "billed",
                nothing: "No expenses in this period",
                tone: () => "info",
              },
            ]}
          />
        )}
      </div>
    </>
  );
}
