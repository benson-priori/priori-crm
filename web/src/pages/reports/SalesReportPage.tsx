import { BalancesTable, NoRows } from "@/components/reports/BalancesTable";
import { BarChart } from "@/components/reports/BarChart";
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
import { shareOf } from "@/lib/reports/figures";
import { lineKey } from "@/lib/reports/statement";
import { viewOf } from "@/lib/reports/views";
import { SECTIONS } from "@/lib/sections";
import { COUNTED } from "@/lib/statuses";
import type { SalesEntry, SalesReport } from "@/services/reports";

const { salesReport: SECTION } = SECTIONS;

/** What was sold and collected in a period, and what is still owed. */
export default function SalesReportPage() {
  const report = useReport<SalesReport>("reports/sales", "customerId");
  return (
    <ReportFrame
      report={report}
      title={SECTION.label}
      description="Invoices and the money received on them"
      party="customer"
      tabs={<ReportTabs section={SECTION} party="customerId" state={report} />}
    >
      {(data) => <Body report={report} data={data} />}
    </ReportFrame>
  );
}

function Body({
  report,
  data,
}: {
  report: Report<SalesReport>;
  data: SalesReport;
}) {
  const link = usePageLink();
  const { metrics, comparison, changes, currency, period } = data;
  const customerId = report.filter("customerId");
  const change = (name: keyof typeof metrics, good?: "down" | "neither") => (
    <Change
      amount={metrics[name]}
      previous={comparison?.[name]}
      percent={changes?.[name]}
      {...(good && { good })}
    />
  );
  /** Their own page has the same list, of one customer. */
  const records = (
    section: typeof SECTIONS.invoices | typeof SECTIONS.payments,
    query: object
  ) =>
    customerId
      ? link(section) &&
        link(
          SECTIONS.customers,
          { ...report.days, ...query },
          `/${customerId}${section.path}`
        )
      : link(section, { ...report.days, ...query });
  const here = (changes: object) =>
    pageAt(SECTION.path, { ...report.carried, customerId, ...changes });
  const invoices = records(SECTIONS.invoices, { statuses: COUNTED.invoice });
  const collected = shareOf(metrics.collected, metrics.total_invoiced);
  const overdue = metrics.overdue_count > 0;
  const views = [
    { value: "invoices", label: "Invoices", count: metrics.invoice_count },
    {
      value: "customers",
      label: "Customer balances",
      count: data.customers.length,
    },
    { value: "items", label: "Items", count: data.items.length },
  ];
  const view = viewOf(report, views);

  // An item is a line of the income statement, which is of every customer.
  const statement = !customerId && link(SECTIONS.incomeStatement);
  const itemLink = ({ item }: SalesReport["items"][number]) =>
    pageAt(SECTIONS.incomeStatement.path, {
      ...report.carried,
      open: lineKey("revenue", item),
    });

  return (
    <>
      <FigureStrip
        label="Sales"
        figures={[
          {
            label: "Total sales",
            value: <Money amount={metrics.net_revenue} currency={currency} />,
            note: <>Excluding VAT {change("net_revenue")}</>,
            to: here({ view: "items" }),
          },
          {
            label: "Total invoiced",
            value: (
              <Money amount={metrics.total_invoiced} currency={currency} />
            ),
            note: (
              <>
                {plural(metrics.invoice_count, "invoice")}{" "}
                {change("total_invoiced")}
              </>
            ),
            to: invoices,
          },
          {
            label: "Collected",
            value: <Money amount={metrics.collected} currency={currency} />,
            note: (
              <>
                {collected === null
                  ? plural(metrics.payment_count, "payment")
                  : `${collected}% of invoiced`}{" "}
                {change("collected")}
              </>
            ),
            to: records(SECTIONS.payments, {}),
          },
          {
            label: "Outstanding",
            value: (
              <Money amount={metrics.outstanding_balance} currency={currency} />
            ),
            note: (
              <>
                On <DateText value={period.date_to} />{" "}
                {change("outstanding_balance", "down")}
              </>
            ),
            to: here({ view: "customers" }),
          },
          {
            label: "Overdue",
            value: (
              <Money amount={metrics.overdue_balance} currency={currency} />
            ),
            note: (
              <>
                {plural(metrics.overdue_count, "invoice")}{" "}
                {change("overdue_balance", "down")}
              </>
            ),
            tone: overdue ? "bad" : undefined,
            to: here({ view: "customers" }),
          },
          ...(isZero(metrics.customer_credit)
            ? []
            : [
                {
                  label: "Customer credit",
                  value: (
                    <Money
                      amount={metrics.customer_credit}
                      currency={currency}
                    />
                  ),
                  note: "Paid above what was owed",
                  to: here({ view: "customers" }),
                },
              ]),
        ]}
      />
      <BarChart
        title="Invoiced and collected"
        currency={currency}
        granularity={data.granularity}
        series={[
          { label: "Invoiced", colour: "other" },
          { label: "Collected", colour: "in" },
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
          view !== "items" && (
            <>
              Amounts in {currency}. Paid and balance on{" "}
              <DateText value={period.date_to} />
            </>
          )
        }
      />
      {view === "invoices" && (
        <ReportLedger<SalesEntry>
          path={report.path}
          kind="invoice"
          query={report.exact}
          net={({ net_revenue }) => net_revenue}
          totals={{
            net: metrics.net_revenue,
            tax: metrics.tax_collected,
            amount: metrics.total_invoiced,
          }}
          rowLink={
            link(SECTIONS.invoices) === undefined
              ? undefined
              : ({ id }) => `${SECTIONS.invoices.path}/${id}`
          }
          columns={[
            {
              key: "customer",
              header: "Customer",
              cell: ({ customer_name }) => (
                <span className="min-w-0 break-words">{customer_name}</span>
              ),
            },
          ]}
        />
      )}
      {view === "customers" && (
        <BalancesTable
          side="customer"
          rows={data.customers.map((row) => ({
            id: row.customer_id,
            name: row.customer_name,
            charged: row.invoiced,
            paid: row.collected,
            outstanding: row.outstanding,
            overdue: row.overdue,
            credit: row.credit,
          }))}
          totals={{
            charged: metrics.total_invoiced,
            paid: metrics.collected,
            outstanding: metrics.outstanding_balance,
            overdue: metrics.overdue_balance,
            credit: metrics.customer_credit,
          }}
          rowLink={({ id }) =>
            pageAt(SECTION.path, { ...report.carried, customerId: id })
          }
        />
      )}
      {view === "items" &&
        (data.items.length === 0 ? (
          <NoRows title="Nothing sold in this period" />
        ) : (
          <DataTable
            label="Sales by item"
            rows={data.items}
            rowKey={({ item }) => item}
            {...(statement && { rowLink: itemLink })}
            columns={[
              {
                key: "item",
                header: "Item",
                cell: ({ item }) => <span className="break-words">{item}</span>,
              },
              {
                key: "count",
                header: "Invoices",
                align: "end",
                cell: ({ invoice_count }) => formatNumber(invoice_count),
              },
              {
                key: "net",
                header: "Excluding VAT",
                align: "end",
                total: <AmountText amount={metrics.net_revenue} />,
                cell: ({ net_revenue }) => <AmountText amount={net_revenue} />,
              },
              {
                key: "share",
                header: "Share",
                cell: ({ net_revenue }) => (
                  <ShareText part={net_revenue} whole={metrics.net_revenue} />
                ),
              },
            ]}
          />
        ))}
    </>
  );
}
