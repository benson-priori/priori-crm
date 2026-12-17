/** Quotes of the Sales Desk. An accepted one becomes one in Business Central. */
import { apiGet, apiSend, type Query } from "@/lib/api";
import {
  toSalesQuote,
  type PreviewAsked,
  type SalesQuoteValues,
} from "@/lib/sales-desk/quote-form";
import type { Schema } from "@/lib/schema";
import type { FileAt } from "@/services/files";

export type SalesQuote = Schema<"SalesQuoteResponse">;
export type SalesQuoteRow = Schema<"SalesQuoteSummary">;
export type SalesQuotePreview = Schema<"SalesQuotePreview">;

export const SALES_QUOTES = "sales-desk/quotes";

export const getSalesQuote = (id: string, signal?: AbortSignal) =>
  apiGet<SalesQuote>(`${SALES_QUOTES}/${id}`, undefined, signal);

export const getSalesQuoteCounts = (query: Query, signal?: AbortSignal) =>
  apiGet<Schema<"SalesQuoteCounts">>(`${SALES_QUOTES}/counts`, query, signal);

/** The newest of one deal. */
export const getQuotesOfDeal = async (dealId: string, signal?: AbortSignal) =>
  (
    await apiGet<{ items: SalesQuoteRow[] }>(
      SALES_QUOTES,
      { dealId, per_page: 50 },
      signal
    )
  ).items;

/** What lines would cost. Nothing is saved. */
export const previewSalesQuote = (
  { body }: PreviewAsked,
  signal?: AbortSignal
) =>
  apiSend<SalesQuotePreview>(
    "POST",
    `${SALES_QUOTES}/preview`,
    body,
    undefined,
    signal
  );

export const createSalesQuote = (values: SalesQuoteValues) =>
  apiSend<SalesQuote>("POST", SALES_QUOTES, {
    ...toSalesQuote(values),
    dealId: values.dealId,
  } satisfies Schema<"SalesQuoteCreate">);

export const updateSalesQuote = (
  { id, version }: Pick<SalesQuote, "id" | "version">,
  values: SalesQuoteValues
) =>
  apiSend<SalesQuote>("PUT", `${SALES_QUOTES}/${id}`, toSalesQuote(values), {
    expectedVersion: version,
  });

export const deleteSalesQuote = (id: string) =>
  apiSend<unknown>("DELETE", `${SALES_QUOTES}/${id}`);

/** `duplicate` makes a new draft, `sync` the quote in Business Central. */
export const doToSalesQuote = (
  id: string,
  action: "mark-sent" | "accept" | "decline" | "duplicate" | "sync"
) => apiSend<SalesQuote>("POST", `${SALES_QUOTES}/${id}/${action}`);

export const salesQuotePdf = (id: string): FileAt => ({
  path: `${SALES_QUOTES}/${id}/pdf`,
});
