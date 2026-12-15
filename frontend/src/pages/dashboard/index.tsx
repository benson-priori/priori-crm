import { InlineSelect } from "@/components/ui/InlineSelect";
import { MetricCard, type MetricChange } from "@/components/ui/MetricCard";
import { ReportPeriodPicker } from "@/components/ui/ReportPeriodPicker";
import { useReportingDate } from "@/hooks/useReportingDate";
import { CURRENCY_OPTIONS, DEFAULT_CURRENCY } from "@/lib/constants";
import {
  defaultReportPeriod,
  isReportPeriodReady,
  resolveReportPeriod,
  type ReportPeriodFilter,
} from "@/lib/reportUtils";
import { formatCurrency, formatDelta } from "@/lib/utils";
import {
  getDashboard,
  type Dashboard,
  type KeyFigure,
} from "@/services/dashboardApi";
import { useEffect, useRef, useState } from "react";

/** Whether a rise is welcome; "neutral" says neither. */
type Rise = "good" | "bad" | "neutral";

function changeOf(figure: KeyFigure, rise: Rise): MetricChange | null {
  const change: MetricChange | null = figure.is_new
    ? { text: "New", tone: rise === "good" ? "positive" : "negative" }
    : formatDelta(figure.change_percent, { invert: rise === "bad" });
  return change && rise === "neutral" ? { ...change, tone: "neutral" } : change;
}

/**
 * The key figures of one period and currency, as the reports show them.
 *
 * Managers and admins see all six; members see what is owed, which is all the
 * API sends them.
 */
export default function DashboardPage() {
  const reportingDay = useReportingDate();
  const [currency, setCurrency] = useState(DEFAULT_CURRENCY);
  const [period, setPeriod] = useState<ReportPeriodFilter>(() =>
    defaultReportPeriod(reportingDay),
  );
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { dateFrom, dateTo } = resolveReportPeriod(period, reportingDay);
  const periodReady = isReportPeriodReady(period, reportingDay);

  // Stale-response guard: only the latest request may write state.
  const seqRef = useRef(0);
  useEffect(() => {
    const seq = ++seqRef.current;
    // Never leave one period's or currency's figures under another's label.
    setDashboard(null);
    setError(null);
    if (!periodReady) return;
    getDashboard({ range: "custom", dateFrom, dateTo }, currency)
      .then((data) => {
        if (seq === seqRef.current) setDashboard(data);
      })
      .catch((err) => {
        if (seq === seqRef.current)
          setError(err instanceof Error ? err.message : "Failed to load the dashboard");
      });
  }, [periodReady, dateFrom, dateTo, currency]);

  const amount = (value: string) =>
    formatCurrency(Number(value), dashboard?.currency ?? currency);
  const card = (label: string, figure: KeyFigure, rise: Rise) => (
    <MetricCard
      key={label}
      label={label}
      value={amount(figure.amount)}
      change={changeOf(figure, rise)}
    />
  );
  const owed = (label: string, balance: Dashboard["receivables"]) =>
    Number(balance.overdue) > 0
      ? `${label} (${amount(balance.overdue)} overdue)`
      : label;

  return (
    <section>
      <div className="mb-4 flex flex-col gap-4 sm:w-full sm:flex-row sm:items-center sm:justify-end-safe">
        <InlineSelect
          options={CURRENCY_OPTIONS}
          value={currency}
          onChange={setCurrency}
          aria-label="Display currency"
          triggerClassName="bg-white px-4 py-3 rounded-2xl"
        />
        <ReportPeriodPicker value={period} onChange={setPeriod} triggerClassName="bg-white" />
      </div>

      {error && (
        <div className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
          {error}
        </div>
      )}

      {dashboard && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {dashboard.financials && (
            <>
              {card("Revenue (excl. VAT)", dashboard.financials.revenue, "good")}
              {card("Expenses (excl. VAT)", dashboard.financials.expenses, "bad")}
              {card("Net profit", dashboard.financials.net_profit, "good")}
              {card("Cash balance", dashboard.financials.cash_balance, "good")}
            </>
          )}
          {card(owed("Receivables today", dashboard.receivables), dashboard.receivables, "bad")}
          {card(owed("Payables today", dashboard.payables), dashboard.payables, "neutral")}
        </div>
      )}
    </section>
  );
}
