import { TriangleAlert } from "lucide-react";

import { NoRows } from "@/components/reports/BalancesTable";
import { ReportFrame } from "@/components/reports/ReportFrame";
import { ReportViews } from "@/components/reports/ReportViews";
import { Badge } from "@/components/ui/Badge";
import { ButtonLink } from "@/components/ui/Button";
import { Change } from "@/components/ui/Change";
import { DataTable, ListTable } from "@/components/ui/DataTable";
import { FigureStrip } from "@/components/ui/Facts";
import { AmountText, DateText, Money } from "@/components/ui/Figures";
import { NarrowedChips } from "@/components/ui/NarrowedChips";
import { Pagination } from "@/components/ui/Pagination";
import { useList } from "@/hooks/useList";
import { usePageLink } from "@/hooks/usePageLink";
import { useReport, type Report } from "@/hooks/useReport";
import { reportTaxLabel } from "@/lib/documents/tax";
import { formatNumber, plural } from "@/lib/formats";
import {
  addAmounts,
  isNegative,
  isZero,
  plainDecimal,
  subtractAmounts,
} from "@/lib/numbers";
import { pageAt, type Query } from "@/lib/query";
import { viewOf } from "@/lib/reports/views";
import { SECTIONS } from "@/lib/sections";
import type { TaxReport, TaxTransaction } from "@/services/reports";

type TaxRow = TaxReport["sales_by_tax_type"][number];

/** What narrows the documents below to one row above them. */
const FILTERS = ["taxType", "taxRate", "estimatedOnly"] as const;

const VIEWS = [
  { value: "sales", label: "Sales" },
  { value: "purchases", label: "Purchases" },
];

/** VAT on sales less VAT on purchases: an estimate, not a return. */
export default function TaxReportPage() {
  const report = useReport<TaxReport>("reports/taxes");
  return (
    <ReportFrame
      report={report}
      title={SECTIONS.taxReport.label}
      description="An estimate of VAT from the invoices and expenses recorded here"
    >
      {(data) => <Body report={report} data={data} />}
    </ReportFrame>
  );
}

function Body({
  report,
  data,
}: {
  report: Report<TaxReport>;
  data: TaxReport;
}) {
  const { metrics, comparison, changes, currency } = data;
  const net = metrics.net_vat_estimate;
  const owed = !isNegative(net);
  const figure = (name: keyof typeof metrics, label: string, note: string) => ({
    label,
    value: <Money amount={metrics[name]} currency={currency} />,
    note: (
      <>
        {note}{" "}
        <Change
          amount={metrics[name]}
          previous={comparison?.[name]}
          percent={changes?.[name]}
          good="neither"
        />
      </>
    ),
  });
  /** The documents behind a row, further down this page. */
  const rows = (view: string, query: Query) =>
    pageAt(SECTIONS.taxReport.path, { ...report.carried, view, ...query });
  const view = viewOf(report, VIEWS);

  return (
    <>
      <FigureStrip
        label="VAT"
        figures={[
          figure("taxable_sales", "Taxable sales", "At the standard rate"),
          figure("vat_collected", "Output VAT", "On sales"),
          figure(
            "taxable_purchases",
            "Taxable purchases",
            "At the standard rate"
          ),
          figure("input_vat_estimate", "Input VAT", "On purchases"),
          {
            label: owed ? "Net VAT payable" : "Net VAT recoverable",
            value: (
              <Money
                amount={owed ? net : subtractAmounts("0", net)}
                currency={currency}
              />
            ),
            note: "Output less input",
          },
        ]}
      />
      <Converted data={data} rows={rows} />
      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <TaxTypes
          title={`Sales: output VAT, in ${currency}`}
          rows={data.sales_by_tax_type}
          rowLink={(query) => rows("sales", query)}
        />
        <TaxTypes
          title={`Purchases: input VAT, in ${currency}`}
          rows={data.purchases_by_tax_type}
          rowLink={(query) => rows("purchases", query)}
        />
      </div>
      <ReportViews
        report={{
          ...report,
          setFilters: (next) =>
            report.setFilters({
              ...next,
              ...Object.fromEntries(FILTERS.map((name) => [name, undefined])),
            }),
        }}
        views={VIEWS}
        note={`Amounts in ${currency}`}
      />
      <Transactions
        key={view}
        sales={view === "sales"}
        query={report.exact}
        currency={currency}
        types={
          view === "sales" ? data.sales_by_tax_type : data.purchases_by_tax_type
        }
      />
      <div className="mt-4 flex gap-2.5 rounded-card bg-warn-bg px-5 py-3.5 text-sm text-warn">
        <TriangleAlert size={15} aria-hidden className="mt-0.5 shrink-0" />
        <div>
          <p>{data.filing_warning}</p>
          <ul className="mt-1.5 list-disc ps-4">
            {(data.limitations ?? []).map((limitation) => (
              <li key={limitation}>{limitation}</li>
            ))}
          </ul>
        </div>
      </div>
    </>
  );
}

/** Which documents were in another currency, and at whose rate. */
function Converted({
  data: { conversion, currency },
  rows,
}: {
  data: TaxReport;
  rows: (view: string, query: Query) => string;
}) {
  const converted = conversion.converted_document_count ?? 0;
  const estimated = conversion.estimated_document_count ?? 0;
  if (converted === 0) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-card bg-info-bg px-5 py-3.5 text-sm text-info">
      <p>
        Converted to {currency}: {plural(converted, "document")} in{" "}
        {(conversion.currencies ?? []).join(", ")}.{" "}
        {estimated > 0
          ? `Without an exchange rate of their own, and so estimated at the rate in Settings: ${formatNumber(estimated)}.`
          : "Each has an exchange rate of its own."}
      </p>
      {estimated > 0 && (
        <span className="flex flex-wrap gap-2">
          {VIEWS.map(({ value, label }) => (
            <ButtonLink
              key={value}
              size="sm"
              to={rows(value, { estimatedOnly: true })}
            >
              Estimated {label.toLowerCase()}
            </ButtonLink>
          ))}
        </span>
      )}
    </div>
  );
}

/** One side by tax type. A row shows its documents below. */
function TaxTypes({
  title,
  rows,
  rowLink,
}: {
  title: string;
  rows: readonly TaxRow[];
  rowLink: (query: Query) => string;
}) {
  const total = (of: (row: TaxRow) => string) => (
    <AmountText amount={addAmounts(rows.map(of))} />
  );
  return (
    <section className="min-w-0">
      <h2 className="mb-2">{title}</h2>
      {rows.length === 0 ? (
        <NoRows title="Nothing in this period" />
      ) : (
        <DataTable
          label={title}
          rows={rows}
          rowKey={({ tax_type, tax_rate }) => `${tax_type}/${tax_rate ?? ""}`}
          rowLink={({ tax_type: taxType, tax_rate: taxRate }) =>
            rowLink({ taxType, taxRate })
          }
          columns={[
            {
              key: "type",
              header: "Tax type",
              cell: ({ tax_type, tax_rate }) =>
                reportTaxLabel(tax_type, tax_rate ?? null),
            },
            {
              key: "value",
              header: "Taxable value",
              align: "end",
              total: total(({ taxable_value }) => taxable_value),
              cell: ({ taxable_value }) => <AmountText amount={taxable_value} />,
            },
            {
              key: "tax",
              header: "VAT",
              align: "end",
              total: total(({ tax_amount }) => tax_amount),
              cell: ({ tax_amount }) => <AmountText amount={tax_amount} />,
            },
            {
              key: "count",
              header: "Documents",
              align: "end",
              cell: ({ document_count }) => formatNumber(document_count ?? 0),
            },
          ]}
        />
      )}
    </section>
  );
}

/** The invoices or expenses behind the figures, each with its own page. */
function Transactions({
  sales,
  query,
  currency,
  types,
}: {
  sales: boolean;
  query: Query;
  currency: string;
  types: readonly TaxRow[];
}) {
  const link = usePageLink();
  const section = sales ? SECTIONS.invoices : SECTIONS.expenses;
  const list = useList<TaxTransaction>("reports/taxes/transactions", {
    filters: FILTERS,
    fixed: { ...query, source: sales ? "invoice" : "expense" },
  });
  const taxType = list.filter("taxType");
  const taxRate = list.filter("taxRate") ?? null;
  const total = (of: (row: TaxRow) => string) =>
    list.narrowed
      ? {}
      : { total: <AmountText amount={addAmounts(types.map(of))} /> };
  return (
    <>
      <NarrowedChips
        onClear={list.setFilters}
        chips={[
          taxType && {
            text: reportTaxLabel(taxType, taxRate),
            clear: { taxType: undefined, taxRate: undefined },
          },
          list.filter("estimatedOnly") === "true" && {
            text: "Converted at the rate in Settings",
            clear: { estimatedOnly: undefined },
          },
        ]}
      />
      <ListTable
        label={sales ? "Sales with VAT" : "Purchases with VAT"}
        list={list}
        rowKey={({ document_id }) => document_id}
        {...(link(section) && {
          rowLink: ({ document_id }: TaxTransaction) =>
            `${section.path}/${document_id}`,
        })}
        columns={[
          {
            key: "reference",
            header: sales ? "Invoice" : "Expense",
            cell: ({ reference }) => (
              <span className="whitespace-nowrap">{reference}</span>
            ),
          },
          {
            key: "date",
            header: "Date",
            cell: ({ date }) => <DateText value={date} />,
          },
          {
            key: "party",
            header: sales ? "Customer" : "Vendor",
            cell: ({ party_name, vendor_reference }) => (
              <span className="min-w-0 break-words max-md:text-end">
                {party_name}
                {vendor_reference && (
                  <span className="block text-xs break-all text-muted">
                    {vendor_reference}
                  </span>
                )}
              </span>
            ),
          },
          {
            key: "net",
            header: "Net",
            align: "end",
            cell: ({ net }) => <AmountText amount={net} />,
            ...total(({ taxable_value }) => taxable_value),
          },
          {
            key: "standard",
            header: "At the standard rate",
            align: "end",
            hideOnPhone: true,
            cell: ({ standard_rated }) => <AmountText amount={standard_rated} />,
          },
          {
            key: "tax",
            header: "VAT",
            align: "end",
            cell: ({ tax_amount }) => (
              <span className={isZero(tax_amount) ? "text-muted" : "text-head"}>
                <AmountText amount={tax_amount} />
              </span>
            ),
            ...total(({ tax_amount }) => tax_amount),
          },
          {
            key: "rate",
            header: "Converted",
            cell: ({ original_currency, exchange_rate, rate_estimated }) =>
              original_currency === currency ? (
                "—"
              ) : (
                <span className="flex flex-wrap items-center gap-1.5 max-md:justify-end">
                  <span className="figures whitespace-nowrap">
                    {original_currency} at {plainDecimal(exchange_rate)}
                  </span>
                  {rate_estimated && <Badge tone="warn">Estimated</Badge>}
                </span>
              ),
          },
        ]}
        empty={{
          title: sales
            ? "No invoices in this period"
            : "No expenses in this period",
        }}
      />
      <Pagination metadata={list.metadata} onPage={list.setPage} stay />
    </>
  );
}
