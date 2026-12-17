/** Quotes. */
import { apiGet, apiSend } from "@/lib/api";
import { documentBody, type DocumentValues } from "@/lib/documents/form";
import type { Schema } from "@/lib/schema";

export type Quote = Schema<"QuoteResponse">;
export type QuoteRow = Schema<"QuoteSummary">;
export type QuoteCounts = Schema<"QuoteStatusCounts">;
export type QuoteTotals = Schema<"QuoteTotals">;

const body = (values: DocumentValues, vatRate: string | null) => ({
  ...documentBody(values, vatRate),
  customerId: values.partyId,
  transactionDate: values.date,
  dueDate: values.dueDate,
  rfqRfpNumber: values.reference,
});

export const getQuote = (id: string, signal?: AbortSignal) =>
  apiGet<Quote>(`quotes/${id}`, undefined, signal);

export const getQuoteCounts = (customerId?: string, signal?: AbortSignal) =>
  apiGet<QuoteCounts>("quotes/counts", { customerId }, signal);

export const getQuoteTotals = (signal?: AbortSignal) =>
  apiGet<QuoteTotals[]>("quotes/totals", undefined, signal);

export const createQuote = (values: DocumentValues) =>
  apiSend<Quote>(
    "POST",
    "quotes",
    body(values, null) satisfies Schema<"QuoteCreate">
  );

export const updateQuote = (quote: Quote, values: DocumentValues) =>
  apiSend<Quote>(
    "PUT",
    `quotes/${quote.id}`,
    body(values, quote.vat_rate ?? null) satisfies Schema<"QuoteUpdate">,
    { expected_version: quote.version }
  );

export const markQuoteSent = (id: string) =>
  apiSend<Quote>("POST", `quotes/${id}/mark-sent`, {});

export const acceptQuote = (id: string) =>
  apiSend<Quote>("POST", `quotes/${id}/approve`, {});

export const convertQuote = (id: string) =>
  apiSend<Schema<"QuoteConvertToInvoiceResponse">>(
    "POST",
    `quotes/${id}/convert-to-invoice`
  );

export const duplicateQuote = (id: string) =>
  apiSend<Quote>("POST", `quotes/${id}/duplicate`);

export const deleteQuote = (id: string) =>
  apiSend<undefined>("DELETE", `quotes/${id}`);
