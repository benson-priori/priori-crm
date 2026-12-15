/**
 * Reports API service.
 *
 * All report endpoints under /api/v1/reports/*.
 * Types are hand-declared to match the Pydantic schemas in
 * api/app/modules/reports/schemas.py — no generated types needed.
 *
 * Decimal amounts come back as strings; convert with Number(val) at display time.
 * Period: always sends range=custom + dateFrom + dateTo (from ReportPeriodPicker).
 */

import { apiDownloadWithFilename, apiGet } from "@/lib/api";
import { DEFAULT_CURRENCY } from "@/lib/constants";
import { buildReportPeriodParams, type ReportPeriodFilter } from "@/lib/reportUtils";
import type { PaginatedApiResponse } from "@/lib/types";
import { chooseDownloadFilename, saveBlob } from "@/lib/utils";


// Shared period resolver

function periodParams(
  period: ReportPeriodFilter,
  currency: string = DEFAULT_CURRENCY,
  reportingDate?: string
): Record<string, string | number | boolean | undefined> {
  return buildReportPeriodParams(period, currency, reportingDate);
}


// Sales schemas

export interface SalesSummaryMetrics {
  subtotal: string;
  discount_total: string;
  net_revenue: string;
  tax_collected: string;
  total_invoiced: string;
  invoice_count: number;
  outstanding_balance: string;
  overdue_balance: string;
}

export interface SalesByCustomer {
  customer_id: string;
  customer_name: string;
  invoice_count: number;
  net_revenue: string;
}

export interface SalesByItem {
  item: string;
  invoice_count: number;
  net_revenue: string;
}

export interface SalesReportSummaryResponse {
  period: ReportPeriod;
  currency: string;
  metrics: SalesSummaryMetrics;
  customers: SalesByCustomer[];
  items: SalesByItem[];
}

export interface SalesLedgerEntry {
  id: string;
  customer_name: string;
  reference: string;
  number: string;
  date: string;
  status: string;
  currency: string;
  subtotal: string;
  discount: string;
  net_revenue: string;
  amount: string;
  tax: string;
  balance_due: string;
}

export interface SalesStatusCounts {
  all: number;
  sent: number;
  partial: number;
  paid: number;
  overdue: number;
}

// Purchases schemas

export interface PurchasesStatusCounts {
  all: number;
  pending: number;
  partial: number;
  paid: number;
  overdue: number;
}

export interface PurchasesSummaryMetrics {
  total_expenses: string;
  actual_spend: string;
  input_vat_estimate: string;
  expense_count: number;
  outstanding_payables: string;
  po_count: number;
  po_ordered: string;
  po_not_yet_billed: string;
}

export interface PurchasesByVendor {
  vendor_id: string;
  vendor_name: string;
  actual_spend: string;
}

export interface PurchasesReportSummaryResponse {
  period: ReportPeriod;
  currency: string;
  metrics: PurchasesSummaryMetrics;
  vendors: PurchasesByVendor[];
}

export interface PurchasesLedgerEntry {
  id: string;
  vendor_name: string;
  reference: string;
  number: string;
  category: string;
  date: string;
  status: string;
  currency: string;
  amount: string;
  tax: string;
  balance_due: string;
}

// Tax schemas

export interface TaxSummaryMetrics {
  vat_collected: string;
  input_vat_estimate: string;
  net_vat_estimate: string;
}

export interface TaxByTypeRow {
  tax_type: string;
  tax_rate: string | null;
  taxable_value: string;
  tax_amount: string;
  document_count: number;
}

export interface TaxConversion {
  currencies: string[];
  converted_document_count: number;
  estimated_document_count: number;
  settings_rates: Record<string, string>;
}

export interface TaxReportResponse {
  period: ReportPeriod;
  currency: string;
  report_label: "VAT reconciliation estimate";
  filing_warning: string;
  limitations: string[];
  conversion: TaxConversion;
  metrics: TaxSummaryMetrics;
  sales_by_tax_type: TaxByTypeRow[];
  purchases_by_tax_type: TaxByTypeRow[];
}

// Aged AR/AP schemas

export interface AgingBuckets {
  current: string;
  days_1_30: string;
  days_31_60: string;
  days_61_90: string;
  days_90_plus: string;
  total: string;
}

export interface AgedReceivableRow {
  customer_id: string;
  customer_name: string;
  current: string;
  days_1_30: string;
  days_31_60: string;
  days_61_90: string;
  days_90_plus: string;
  total: string;
}

export interface AgedReceivablesSummaryResponse {
  currency: string;
  as_of_date: string;
  totals: AgingBuckets;
  customers: AgedReceivableRow[];
}

export interface AgedReceivableDetailRow {
  id: string;
  customer_name: string;
  reference: string;
  number: string;
  transaction_date: string;
  due_date: string;
  status: string;
  total_due: string;
  amount_paid: string;
  balance_due: string;
  bucket: string;
  days_overdue: number;
}

export interface AgedReceivablesDetailResponse {
  currency: string;
  as_of_date: string;
  items: AgedReceivableDetailRow[];
  metadata: import("@/lib/types").PaginationMetadata;
}

export interface AgedPayableRow {
  vendor_id: string;
  vendor_name: string;
  current: string;
  days_1_30: string;
  days_31_60: string;
  days_61_90: string;
  days_90_plus: string;
  total: string;
}

export interface AgedPayablesSummaryResponse {
  currency: string;
  as_of_date: string;
  totals: AgingBuckets;
  vendors: AgedPayableRow[];
}

// Shared backend period type (in responses)

export interface ReportPeriod {
  range: string;
  date_from: string;
  date_to: string;
  label: string;
  comparison: string;
  compare_from: string | null;
  compare_to: string | null;
  compare_label: string | null;
}

// Aging utilities

export const AGING_BUCKET_LABELS: Record<string, string> = {
  current: "Current",
  "1_30": "1-30 days",
  "31_60": "31-60 days",
  "61_90": "61-90 days",
  "90_plus": "90+ days",
};

export const AGING_BUCKET_ORDER = [
  "current",
  "1_30",
  "31_60",
  "61_90",
  "90_plus",
] as const;

export type AgingBucketKey = (typeof AGING_BUCKET_ORDER)[number];

/** Format days_overdue for display.
 * Negative = not yet due; 0 = due today; positive = days overdue. */
export function formatDaysOverdue(days: number): string {
  if (days < 0) return `Due in ${Math.abs(days)}d`;
  if (days === 0) return "Due today";
  return `${days}d overdue`;
}

// Tax type labels

export const TAX_TYPE_LABELS: Record<string, string> = {
  vat_16: "16% VAT",
  vat_8: "8% VAT (Legacy Unscoped)",
  petroleum_vat_13: "13% VAT (Petroleum)",
  petroleum_vat_8: "8% VAT (Petroleum)",
  vat_0: "0% VAT (Zero-rated)",
  vat_custom: "Custom VAT",
  exempt: "Exempt",
  no_tax: "No Tax",
  unreconciled_historical: "Historical Stored VAT (Base Unavailable)",
};

export function formatTaxTypeLabel(row: TaxByTypeRow): string {
  if (row.tax_type !== "vat_custom") {
    return TAX_TYPE_LABELS[row.tax_type] ?? row.tax_type;
  }
  const rate = (Number(row.tax_rate ?? 0) * 100)
    .toFixed(4)
    .replace(/\.?0+$/, "");
  return `${rate}% VAT (Custom)`;
}

// Sales API

export function getSalesReport(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  reportingDate?: string
) {
  return apiGet<SalesReportSummaryResponse>(
    "reports/sales", periodParams(period, currency, reportingDate)
  );
}

export function getSalesLedger(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  options: {
    status?: string;
    search?: string;
    perPage?: number;
    cursor?: string;
    page?: number;
    withTotal?: boolean;
  } = {},
  reportingDate?: string
) {
  return apiGet<PaginatedApiResponse<SalesLedgerEntry>>("reports/sales/ledger", {
    ...periodParams(period, currency, reportingDate),
    status: options.status,
    search: options.search,
    cursor: options.cursor,
    page: options.page,
    withTotal: options.withTotal,
    per_page: options.perPage,
  });
}

export function getSalesCounts(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  options: {
    search?: string;
  } = {},
  reportingDate?: string
) {
  return apiGet<SalesStatusCounts>(
    "reports/sales/counts",
    {
      ...periodParams(period, currency, reportingDate),
      search: options.search,
    }
  );
}

export async function exportSalesReport(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  reportingDate?: string
) {
  const download = await apiDownloadWithFilename(
    "reports/sales/export",
    periodParams(period, currency, reportingDate)
  );
  const p = buildReportPeriodParams(period, currency, reportingDate);
  saveBlob(
    download.blob,
    chooseDownloadFilename(
      download.filename,
      `sales-report-${p.dateFrom}-${p.dateTo}.xlsx`
    )
  );
}

// Purchases API

export function getPurchasesReport(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  reportingDate?: string
) {
  return apiGet<PurchasesReportSummaryResponse>(
    "reports/purchases",
    periodParams(period, currency, reportingDate)
  );
}

export function getPurchasesLedger(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  options: {
    status?: string;
    search?: string;
    perPage?: number;
    cursor?: string;
    page?: number;
    withTotal?: boolean;
  } = {},
  reportingDate?: string
) {
  return apiGet<PaginatedApiResponse<PurchasesLedgerEntry>>("reports/purchases/ledger", {
    ...periodParams(period, currency, reportingDate),
    status: options.status,
    search: options.search,
    cursor: options.cursor,
    page: options.page,
    withTotal: options.withTotal,
    per_page: options.perPage,
  });
}

export function getPurchasesCounts(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  options: {
    search?: string;
  } = {},
  reportingDate?: string
) {
  return apiGet<PurchasesStatusCounts>("reports/purchases/counts", {
    ...periodParams(period, currency, reportingDate),
    search: options.search,
  });
}

export async function exportPurchasesReport(
  period: ReportPeriodFilter,
  currency = DEFAULT_CURRENCY,
  reportingDate?: string
) {
  const download = await apiDownloadWithFilename(
    "reports/purchases/export",
    periodParams(period, currency, reportingDate)
  );
  const p = buildReportPeriodParams(period, currency, reportingDate);
  saveBlob(
    download.blob,
    chooseDownloadFilename(
      download.filename,
      `purchases-report-${p.dateFrom}-${p.dateTo}.xlsx`
    )
  );
}

// Tax API

export function getTaxReport(
  period: ReportPeriodFilter,
  options: { reportingDate?: string } = {}
) {
  return apiGet<TaxReportResponse>(
    "reports/taxes",
    periodParams(period, "KES", options.reportingDate)
  );
}

export async function exportTaxes(
  period: ReportPeriodFilter,
  options: { reportingDate?: string } = {}
) {
  const download = await apiDownloadWithFilename(
    "reports/taxes/export",
    periodParams(period, "KES", options.reportingDate)
  );
  const p = buildReportPeriodParams(period, "KES", options.reportingDate);
  saveBlob(
    download.blob,
    chooseDownloadFilename(
      download.filename,
      `vat-reconciliation-estimate-${p.dateFrom}-${p.dateTo}.xlsx`
    )
  );
}


// Aged AR/AP API

export function getAgedReceivables(currency = DEFAULT_CURRENCY) {
  return apiGet<AgedReceivablesSummaryResponse>("reports/aged-receivables", { currency });
}

export function getAgedReceivablesDetail(
  currency = DEFAULT_CURRENCY,
  page = 1,
  perPage = 25
) {
  return apiGet<AgedReceivablesDetailResponse>("reports/aged-receivables/detail", {
    currency,
    page,
    per_page: perPage,
  });
}

export function getAgedPayables(currency = DEFAULT_CURRENCY) {
  return apiGet<AgedPayablesSummaryResponse>("reports/aged-payables", { currency });
}
