/** The financial reports. Only for managers and admins; the API audits each. */
import { apiGet, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type ReportPeriod = Schema<"ReportPeriod">;
export type SalesReport = Schema<"SalesReportSummaryResponse">;
export type SalesEntry = Schema<"SalesLedgerEntry">;
export type PurchasesReport = Schema<"PurchasesReportSummaryResponse">;
export type PurchasesEntry = Schema<"PurchasesLedgerEntry">;
export type OrderEntry = Schema<"PurchaseOrderEntry">;
export type TaxReport = Schema<"TaxReportResponse">;
export type TaxTransaction = Schema<"TaxTransaction">;
export type AgedReceivables = Schema<"AgedReceivablesSummaryResponse">;
export type AgedPayables = Schema<"AgedPayablesSummaryResponse">;
export type IncomeStatement = Schema<"IncomeStatementResponse">;
export type IncomeTransaction = Schema<"IncomeStatementTransaction">;
export type Cashflow = Schema<"CashflowResponse">;
export type CashTransaction = Schema<"CashflowEntry">;
/** An amount beside the one of the comparison period. */
export type StatementFigure = Schema<"Figure">;

/**
 * Their places in the API. Each has `/pdf` and `/export` below it, and what
 * it is made of, such as `/ledger`.
 */
export type ReportPath =
  | `reports/${"sales" | "purchases" | "taxes"}`
  | `reports/aged-${"receivables" | "payables"}`
  | `statements/${"income-statement" | "cashflow"}`;

export const getReport = <T>(
  path: ReportPath,
  query: Query,
  signal?: AbortSignal
) => apiGet<T>(path, query, signal);

/** How many documents have each status, for the tabs. */
export const getReportCounts = (
  path: ReportPath,
  query: Query,
  signal?: AbortSignal
) => apiGet<Record<string, number>>(`${path}/counts`, query, signal);
