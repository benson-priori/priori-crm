/**
 * What quotes, invoices and purchase orders do the same way. `path` is their
 * place in the API, such as "invoices". Statements are emailed this way too.
 */
import { apiFile, apiGet, apiSend, type Query } from "@/lib/api";
import type { Calculation } from "@/lib/documents/form";
import { saveFile } from "@/lib/files";
import type { Schema } from "@/lib/schema";
import type { StatementPath } from "@/services/statements";

export type DocumentPath = "quotes" | "invoices" | "purchase-orders";

/** One thing to email: a document, or a statement for a period. */
export interface EmailedAt {
  path: `${DocumentPath}/${string}` | StatementPath;
  query?: Query | undefined;
}

export type EmailDraft = Schema<"DocumentEmailDraft">;

export interface Totals {
  subtotal: string;
  discount_value: string;
  tax_total: string;
  total_due: string;
  /** What each line comes to, in the order they were sent. */
  lineTotals: number[];
}

/** Add a document up without saving it. The API does all the arithmetic. */
export async function calculateTotals(
  path: DocumentPath,
  { lines, query }: Calculation,
  signal?: AbortSignal
): Promise<Totals> {
  const { line_items = [], ...totals } = await apiSend<
    Schema<"InvoiceCalculationResponse">
  >("POST", `${path}/calculate`, lines, query, signal);
  return {
    ...totals,
    lineTotals: line_items.map((line) => Number(line.line_total)),
  };
}

export const getEmailDraft = (
  { path, query }: EmailedAt,
  signal?: AbortSignal
) => apiGet<EmailDraft>(`${path}/email-draft`, query, signal);

/** Emails it, which also issues a draft. The answer says how it went. */
export const sendDocument = (
  { path, query }: EmailedAt,
  email: Schema<"InvoiceSendRequest">
) =>
  apiSend<Schema<"InvoiceSendResponse">>("POST", `${path}/send`, email, query);

export async function downloadPdf(
  path: DocumentPath,
  id: string,
  reference: string
): Promise<void> {
  const { blob, filename } = await apiFile(`${path}/${id}/pdf`);
  saveFile(blob, filename ?? `${reference}.pdf`);
}

/** The rows of a list, as it is filtered now, in a spreadsheet. */
export async function downloadExcel(
  path: DocumentPath,
  filters: Readonly<Record<string, string | readonly string[] | undefined>>
): Promise<void> {
  const { blob, filename } = await apiFile(`${path}/export/excel`, {
    ...filters,
    includeLineItems: true,
  });
  saveFile(blob, filename ?? `${path}.xlsx`);
}
