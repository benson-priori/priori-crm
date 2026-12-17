import { BalancesTable, NoRows } from "@/components/reports/BalancesTable";
import { BarChart } from "@/components/reports/BarChart";
import { OrderCommitments } from "@/components/reports/OrderCommitments";
import { ReportFrame } from "@/components/reports/ReportFrame";
import { ReportLedger } from "@/components/reports/ReportLedger";
import { ReportTabs } from "@/components/reports/ReportTabs";
import { ReportViews } from "@/components/reports/ReportViews";
import { ShareText } from "@/components/reports/ShareText";
import { Change } from "@/components/ui/Change";
import { DataTable } from "@/components/ui/DataTable";
import { FigureStrip } from "@/components/ui/Facts";
import { AmountText, DateText, Money } from "@/components/ui/Figures";
import { usePageLink } from "@/hooks/usePageLink";
import { useReport, type Report } from "@/hooks/useReport";
import { formatNumber, plural } from "@/lib/formats";
import { isZero } from "@/lib/numbers";
import { pageAt } from "@/lib/query";
import { viewOf } from "@/lib/reports/views";
import { SECTIONS } from "@/lib/sections";
import type { PurchasesEntry, PurchasesReport } from "@/services/reports";

const { purchasesReport: SECTION } = SECTIONS;

/** What was spent and paid in a period, and what is still owed. */
export default function PurchasesReportPage() {
  const report = useReport<PurchasesReport>("reports/purchases", "vendorId");
  return (
    <ReportFrame
      report={report}
      title={SECTION.label}
      description="Expenses and the payments on them. Purchase orders are kept apart."
      party="vendor"
      tabs={<ReportTabs section={SECTION} party="vendorId" state={report} />}
    >
      {(data) => <Body report={report} data={data} />}
    </ReportFrame>
  );
}

function Body({
  report,
  data,
}: {
  report: Report<PurchasesReport>;
  data: PurchasesReport;
}) {
  const link = usePageLink();
  const { metrics, comparison, changes, currency, period } = data;
  const vendorId = report.filter("vendorId");
  const change = (name: keyof typeof metrics, good?: "down" | "neither") => (
    <Change
      amount={metrics[name]}
      previous={comparison?.[name]}
      percent={changes?.[name]}
      {...(good && { good })}
    />
  );
  // The statuses leave the cancelled ones out, as the report does.
  const expenses = (query: object = {}) =>
    link(SECTIONS.expenses, {
      ...report.days,
      vendorId,
      statuses: ["pending", "partial", "overdue", "paid"],
      ...query,
    });
  // Only a vendor's page lists payments made; the cashflow has them all.
  const payments = vendorId
    ? link(SECTIONS.expenses) &&
      link(SECTIONS.vendors, report.days, `/${vendorId}/payments`)
    : link(SECTIONS.cashflow, report.carried);
  const here = (view: string) =>
    pageAt(SECTION.path, { ...report.carried, vendorId, view });
  const views = [
    { value: "expenses", label: "Expenses", count: metrics.expense_count },
    { value: "vendors", label: "Vendor balances", count: data.vendors.length },
    { value: "categories", label: "Categories", count: data.categories.length },
    { value: "orders", label: "Purchase orders", count: metrics.po_count },
  ];
  const view = viewOf(report, views);

  return (
    <>
      <FigureStrip
        label="Purchases"
        figures={[
          {
            label: "Total expenses",
            value: <Money amount={metrics.total_expenses} currency={currency} />,
            note: (
              <>
                {plural(metrics.expense_count, "expense")}, including VAT{" "}
                {change("total_expenses", "down")}
              </>
            ),
            to: expenses(),
          },
          {
            label: "Excluding VAT",
            value: <Money amount={metrics.actual_spend} currency={currency} />,
            note: (
              <>As in the income statement {change("actual_spend", "down")}</>
            ),
            to: here("categories"),
          },
          {
            label: "Paid",
            value: <Money amount={metrics.paid} currency={currency} />,
            note: (
              <>
                {plural(metrics.payment_count, "payment")}{" "}
                {change("paid", "neither")}
              </>
            ),
            to: payments,
          },
          {
            label: "Outstanding payables",
            value: (
              <Money
                amount={metrics.outstanding_payables}
                currency={currency}
              />
            ),
            note: (
              <>
                On <DateText value={period.date_to} />{" "}
                {change("outstanding_payables", "neither")}
              </>
            ),
            to: here("vendors"),
          },
          {
            label: "Overdue",
            value: (
              <Money amount={metrics.overdue_payables} currency={currency} />
            ),
            note: (
              <>
                {plural(metrics.overdue_count, "expense")}{" "}
                {change("overdue_payables", "down")}
              </>
            ),
            tone: metrics.overdue_count > 0 ? "bad" : undefined,
            to: here("vendors"),
          },
          ...(isZero(metrics.vendor_credit)
            ? []
            : [
                {
                  label: "Credit with vendors",
                  value: (
                    <Money amount={metrics.vendor_credit} currency={currency} />
                  ),
                  note: "Paid above what was billed",
                  to: here("vendors"),
                },
              ]),
        ]}
      />
      <FigureStrip
        label="Purchase orders: commitments, not spend"
        figures={[
          {
            label: "Purchase orders placed",
            value: <Money amount={metrics.po_ordered} currency={currency} />,
            note: (
              <>
                {plural(metrics.po_count, "order")}. Commitments, not spend{" "}
                {change("po_ordered", "neither")}
              </>
            ),
            to: here("orders"),
          },
          {
            label: "Not yet billed",
            value: (
              <Money amount={metrics.po_not_yet_billed} currency={currency} />
            ),
            note: (
              <>
                <Money amount={metrics.po_billed} currency={currency} /> billed
              </>
            ),
            to: here("orders"),
          },
        ]}
      />
      <BarChart
        title="Expenses and payments"
        currency={currency}
        granularity={data.granularity}
        series={[
          { label: "Expenses", colour: "out" },
          { label: "Paid", colour: "other" },
        ]}
        buckets={data.buckets.map((bucket) => ({
          from: bucket.bucket_start,
          to: bucket.bucket_end,
          amounts: [bucket.billed, bucket.paid],
        }))}
      />
      <ReportViews
        report={report}
        views={views}
        note={
          <>
            Amounts in {currency}.{" "}
            {view === "orders" ? (
              "Orders are commitments, not spend"
            ) : (
              <>
                Balances on <DateText value={period.date_to} />
              </>
            )}
          </>
        }
      />
      {view === "expenses" && (
        <ReportLedger<PurchasesEntry>
          path={report.path}
          kind="expense"
          query={report.exact}
          net={({ net }) => net}
          totals={{
            net: metrics.actual_spend,
            tax: metrics.input_vat_estimate,
            amount: metrics.total_expenses,
          }}
          rowLink={
            link(SECTIONS.expenses) === undefined
              ? undefined
              : ({ id }) => `${SECTIONS.expenses.path}/${id}`
          }
          columns={[
            {
              key: "vendor",
              header: "Vendor",
              cell: ({ vendor_name, category }) => (
                <span className="min-w-0 break-words max-md:text-end">
                  {vendor_name}
                  <span className="block text-xs text-muted">{category}</span>
                </span>
              ),
            },
          ]}
        />
      )}
      {view === "vendors" && (
        <BalancesTable
          side="vendor"
          rows={data.vendors.map((row) => ({
            id: row.vendor_id,
            name: row.vendor_name,
            charged: row.billed,
            paid: row.paid,
            outstanding: row.outstanding,
            overdue: row.overdue,
            credit: row.credit,
          }))}
          totals={{
            charged: metrics.total_expenses,
            paid: metrics.paid,
            outstanding: metrics.outstanding_payables,
            overdue: metrics.overdue_payables,
            credit: metrics.vendor_credit,
          }}
          rowLink={({ id }) =>
            pageAt(SECTION.path, { ...report.carried, vendorId: id })
          }
        />
      )}
      {view === "categories" &&
        (data.categories.length === 0 ? (
          <NoRows title="No expenses in this period" />
        ) : (
          <DataTable
            label="Expenses by category"
            rows={data.categories}
            rowKey={({ category }) => category}
            {...(link(SECTIONS.expenses) && {
              rowLink: ({ category }: PurchasesReport["categories"][number]) =>
                expenses({ category }) ?? "",
            })}
            columns={[
              {
                key: "category",
                header: "Category",
                cell: ({ category }) => category,
              },
              {
                key: "count",
                header: "Expenses",
                align: "end",
                total: formatNumber(metrics.expense_count),
                cell: ({ expense_count }) => formatNumber(expense_count),
              },
              {
                key: "net",
                header: "Net",
                align: "end",
                total: <AmountText amount={metrics.actual_spend} />,
                cell: ({ net }) => <AmountText amount={net} />,
              },
              {
                key: "total",
                header: "Total",
                align: "end",
                total: <AmountText amount={metrics.total_expenses} />,
                cell: ({ total }) => <AmountText amount={total} />,
              },
              {
                key: "share",
                header: "Share",
                cell: ({ total }) => (
                  <ShareText part={total} whole={metrics.total_expenses} />
                ),
              },
            ]}
          />
        ))}
      {view === "orders" && (
        <OrderCommitments query={report.exact} metrics={metrics} />
      )}
    </>
  );
}
