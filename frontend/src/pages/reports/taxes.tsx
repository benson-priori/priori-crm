/**
 * Tax Report page -- /reports/taxes
 *
 * Displays output VAT, an expense-based input-VAT estimate, and type breakdowns.
 *
 * ALWAYS KES, with foreign documents converted. This is not represented as a filing-ready VAT return.
 * No currency selector on this page.
 * No charts -- MetricCards and sortable Tables only.
 */

import { useReportingDate } from "@/hooks/useReportingDate";
import {
  exportTaxes,
  formatTaxTypeLabel,
  getTaxReport,
  type TaxByTypeRow,
  type TaxReportResponse
} from "@/services/reportsApi";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { LoadingState } from "@/components/ui/LoadingState";
import { MetricCard } from "@/components/ui/MetricCard";
import { ReportPeriodPicker } from "@/components/ui/ReportPeriodPicker";
import { Table } from "@/components/ui/Table";
import { useTableSort } from "@/hooks/useTableSort";
import { buildReportPeriodParams, decimalSign, defaultReportPeriod, isReportPeriodReady, type ReportPeriodFilter } from "@/lib/reportUtils";
import { formatCurrency } from "@/lib/utils";

export default function TaxReportPage() {
  const reportingDay = useReportingDate();
  const [period, setPeriod] = useState<ReportPeriodFilter>(() => defaultReportPeriod(reportingDay));
  const previousReportingDay = useRef(reportingDay);
  const [data, setData] = useState<TaxReportResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  useEffect(() => {
    const previousDefault = defaultReportPeriod(previousReportingDay.current);
    setPeriod((current) =>
      JSON.stringify(current) === JSON.stringify(previousDefault)
        ? defaultReportPeriod(reportingDay)
        : current
    );
    previousReportingDay.current = reportingDay;
  }, [reportingDay]);

  const periodKey = JSON.stringify(buildReportPeriodParams(period, "KES", reportingDay));

  useEffect(() => {
    if (!isReportPeriodReady(period, reportingDay)) return;

    let cancelled = false;
    setIsLoading(true);
    setError(null);
    setData(null);

    getTaxReport(period, { reportingDate: reportingDay })
      .then((res) => { if (!cancelled) setData(res); })
      .catch((err: unknown) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : "Failed to load tax report");
      })
      .finally(() => { if (!cancelled) setIsLoading(false); });

    return () => { cancelled = true; };
  }, [periodKey]);

  const handleExport = async () => {
    if (!isReportPeriodReady(period, reportingDay)) return;
    setIsExporting(true);
    setExportError(null);
    try {
      await exportTaxes(period, {
        reportingDate: reportingDay,
      });
    } catch (err: unknown) {
      setExportError(err instanceof Error ? err.message : "Failed to export tax report");
    } finally {
      setIsExporting(false);
    }
  };

  const salesRows = data?.sales_by_tax_type ?? [];
  const purchasesRows = data?.purchases_by_tax_type ?? [];

  type TaxRow = TaxByTypeRow & { label: string };

  const salesData: TaxRow[] = salesRows.map((r) => ({
    ...r,
    label: formatTaxTypeLabel(r),
  }));
  const purchasesData: TaxRow[] = purchasesRows.map((r) => ({
    ...r,
    label: formatTaxTypeLabel(r),
  }));

  const { sortedData: sortedSales, sortKey: sSortKey, sortDirection: sSortDir, handleSort: sHandleSort } =
    useTableSort(salesData);
  const { sortedData: sortedPurchases, sortKey: pSortKey, sortDirection: pSortDir, handleSort: pHandleSort } =
    useTableSort(purchasesData);

  const fmt = (v: string | undefined) => formatCurrency(Number(v ?? 0), "KES");

  const netVatSign = decimalSign(data?.metrics.net_vat_estimate ?? "0");
  const netVatStatus =
    netVatSign > 0
      ? "output-exceeds-input"
      : netVatSign < 0
        ? "input-exceeds-output"
        : "balanced";
  const netVatClass =
    netVatStatus === "output-exceeds-input"
      ? "border-amber-200 bg-amber-50"
      : netVatStatus === "input-exceeds-output"
        ? "border-emerald-200 bg-emerald-50"
        : "border-gray-200 bg-gray-50";
  const netVatBadgeClass =
    netVatStatus === "output-exceeds-input"
      ? "bg-amber-100 text-amber-700"
      : netVatStatus === "input-exceeds-output"
        ? "bg-emerald-100 text-emerald-700"
        : "bg-gray-200 text-gray-700";
  const netVatLabel =
    netVatStatus === "output-exceeds-input"
      ? "Output exceeds input estimate"
      : netVatStatus === "input-exceeds-output"
        ? "Input estimate exceeds output"
        : "Estimated balance is zero";

  return (
    <div className="flex flex-col space-y-6">
      {/* Header controls card */}
      <div className="bg-transparent rounded-2xl border border-transparent py-4 flex flex-col xl:flex-row justify-between items-start xl:items-center gap-3">
        <div className="min-w-0">
          <p className="font-semibold">{data?.report_label ?? "VAT reconciliation estimate"}</p>
          {/* The filing caveat comes from the backend and must stay on the
              page: this report is an estimate, not the KRA return. Muted so
              the header stays compact. */}
          <p className="mt-1 text-sm text-gray-500">
            {data?.filing_warning ??
              "Confirm against eTIMS, customs, credit/debit notes, and the KRA auto-populated return before filing."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-6">
          <ReportPeriodPicker value={period} onChange={setPeriod} />
          <Button size="sm" variant="outline" onClick={handleExport} disabled={isExporting || !data}>
            {isExporting ? "Exporting..." : "Export Excel"}
          </Button>
        </div>
      </div>

      {data != null && data.conversion.converted_document_count > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          {data.conversion.converted_document_count} document(s) in{" "}
          {data.conversion.currencies.join(", ")} are converted to KES.{" "}
          {data.conversion.estimated_document_count} of them have no exchange rate of
          their own, so the rate in Settings is used as an estimate.
        </div>
      )}

      {(error || exportError) && (
        <div className="p-4 bg-error-50 border border-red-200 rounded-lg text-error-600">
          {error ?? exportError}
        </div>
      )}

      {isLoading ? (
        <LoadingState message="Loading tax report..." className="h-64" />
      ) : data ? (
        <>
          {/* VAT Metrics */}
          <div className="grid gap-4 sm:grid-cols-3">
            <MetricCard
              label="VAT Collected (Sales)"
              value={fmt(data.metrics.vat_collected)}
              change={null}
            />
            <MetricCard
              label="Potential Input VAT (Expenses)"
              value={fmt(data.metrics.input_vat_estimate)}
              change={null}
            />

            <div
              className={[
                "relative flex flex-col justify-between rounded-2xl border px-6 py-3",
                  "relative flex flex-col justify-between rounded-2xl border p-5 gap-2 ",
                netVatClass,
              ].join(" ")}
            >
                <div className="flex items-center justify-between gap-3">
                  <p className="text-gray-500 text-sm leading-4.5">
                    Net VAT Estimate
                  </p>
                <span
                  className={
                      `shrink-0 text-[12px] p-1 rounded-lg ${netVatBadgeClass}`
                  }
                >
                  {netVatLabel}
                </span>
              </div>
                <p className="min-w-0 truncate whitespace-nowrap font-bold text-gray-800 leading-8 text-[clamp(0.875rem,1.35vw,1.5rem)]">
                  {fmt(data.metrics.net_vat_estimate)}
                </p>
            </div>
          </div>

          {/* Sales by Tax Type */}
            <Card padding="lg" className="relative flex flex-col gap-4 rounded-2xl">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <h4 className="text-sm leading-5 text-gray-900 font-semibold">Sales VAT by Type</h4>
              </div>

              <Table
                columns={[
                  { key: "label", header: "Tax Type" },
                  {
                    key: "taxable_value",
                    header: "Taxable Value (KES)",
                    sortKey: "taxable_value",
                    className: "text-right font-medium",
                    render: (r) => fmt(r.taxable_value),
                  },
                  {
                    key: "tax_amount",
                    header: "Tax Amount (KES)",
                    sortKey: "tax_amount",
                    className: "text-right font-medium",
                    render: (r) => fmt(r.tax_amount),
                  },
                  {
                    key: "document_count",
                    header: "Invoices",
                    sortKey: "document_count",
                    className: "text-right font-medium",
                    render: (r) => r.document_count,
                  },
                ]}
                data={sortedSales}
                rowKey={(r) => `${r.tax_type}:${r.tax_rate ?? ""}`}
                sortable
                sortKey={sSortKey ?? undefined}
                sortDirection={sSortDir}
                onSort={sHandleSort}
                emptyMessage="No sales VAT for this period."
              />
            </Card>


          {/* Purchases by Tax Type */}
            <Card padding="lg" className="relative flex flex-col gap-4 rounded-2xl">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <h4 className="text-sm leading-5 text-gray-900 font-semibold">Expense VAT by Type</h4>
              </div>

              <Table
                columns={[
                  { key: "label", header: "Tax Type" },
                  {
                    key: "taxable_value",
                    header: "Taxable Value (KES)",
                    sortKey: "taxable_value",
                    className: "text-right font-medium",
                    render: (r) => fmt(r.taxable_value),
                  },
                  {
                    key: "tax_amount",
                    header: "Tax Amount (KES)",
                    sortKey: "tax_amount",
                    className: "text-right font-medium",
                    render: (r) => fmt(r.tax_amount),
                  },
                  {
                    key: "document_count",
                    header: "Documents",
                    sortKey: "document_count",
                    className: "text-right font-medium",
                    render: (r) => r.document_count,
                  },
                ]}
                data={sortedPurchases}
                rowKey={(r) => `${r.tax_type}:${r.tax_rate ?? ""}`}
                sortable
                sortKey={pSortKey ?? undefined}
                sortDirection={pSortDir}
                onSort={pHandleSort}
                emptyMessage="No purchase VAT for this period."
              />
            </Card>
        </>
      ) : null}
    </div>
  );
}
