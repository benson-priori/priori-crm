/** Invoices, and the payments on them. */
import { apiFile, apiGet, apiSend, type Query } from "@/lib/api";
import { documentBody, type DocumentValues } from "@/lib/documents/form";
import type { Schema } from "@/lib/schema";
import { UNPAID } from "@/lib/statuses";
import {
  payable,
  type NewPayment,
  type Payable,
  type PaymentTotal,
} from "@/services/payments";

export type Invoice = Schema<"InvoiceResponse">;
export type InvoiceRow = Schema<"InvoiceSummary">;
export type InvoiceCounts = Schema<"InvoiceStatusCounts">;
export type InvoiceTotals = Schema<"InvoiceTotals">;
export type Payment = Schema<"PaymentResponse">;
/** A payment in a list, with its invoice and customer. */
export type PaymentRow = Schema<"CustomerPayment">;

/** The newest draft, or undefined when there is none. */
export async function getNewestDraft(): Promise<{ id: string } | undefined> {
  const page = await apiGet<{ items: { id: string }[] }>("invoices", {
    status: "draft",
    per_page: 1,
  });
  return page.items[0];
}

export const getInvoicePdf = (id: string, signal?: AbortSignal) =>
  apiFile(`invoices/${id}/pdf`, undefined, signal);

const body = (values: DocumentValues, vatRate: string | null) => ({
  ...documentBody(values, vatRate),
  customerId: values.partyId,
  transactionDate: values.date,
  dueDate: values.dueDate,
  rfqNumber: values.reference,
});

export const getInvoice = (id: string, signal?: AbortSignal) =>
  apiGet<Invoice>(`invoices/${id}`, undefined, signal);

export const getInvoiceCounts = (query: Query, signal?: AbortSignal) =>
  apiGet<InvoiceCounts>("invoices/counts", query, signal);

/** What is owed, per currency. */
export const getInvoiceTotals = (query: Query, signal?: AbortSignal) =>
  apiGet<InvoiceTotals[]>("invoices/totals", query, signal);

export const createInvoice = (values: DocumentValues) =>
  apiSend<Invoice>("POST", "invoices", {
    ...body(values, null),
    exchangeRate: values.currency === "KES" ? null : values.exchangeRate,
  } satisfies Schema<"InvoiceCreate">);

export const updateInvoice = (invoice: Invoice, values: DocumentValues) =>
  apiSend<Invoice>(
    "PUT",
    `invoices/${invoice.id}`,
    body(values, invoice.vat_rate ?? null) satisfies Schema<"InvoiceUpdate">,
    { expected_version: invoice.version }
  );

export const markInvoiceSent = (id: string) =>
  apiSend<Invoice>("POST", `invoices/${id}/mark-sent`, {});

/** Shillings for one unit of its currency. Null uses the rate in Settings. */
export const setExchangeRate = (
  { id, version }: Pick<Invoice, "id" | "version">,
  exchangeRate: string | null
) =>
  apiSend<Invoice>(
    "PUT",
    `invoices/${id}/exchange-rate`,
    { exchangeRate } satisfies Schema<"ExchangeRateUpdate">,
    { expectedVersion: version }
  );

export const cancelInvoice = (id: string) =>
  apiSend<Invoice>("POST", `invoices/${id}/cancel`);

export const duplicateInvoice = (id: string) =>
  apiSend<Schema<"InvoiceDuplicateResponse">>("POST", `invoices/${id}/duplicate`);

export const deleteInvoice = (id: string) =>
  apiSend<undefined>("DELETE", `invoices/${id}`);

/** A customer's invoices that are still to be paid, the earliest due first. */
export async function getUnpaidInvoices(
  customerId: string,
  signal: AbortSignal
): Promise<InvoiceRow[]> {
  const { items } = await apiGet<{ items: InvoiceRow[] }>(
    "invoices",
    { customerId, statuses: UNPAID.invoice, per_page: 100 },
    signal
  );
  return items.sort((a, b) => a.due_date.localeCompare(b.due_date));
}

/* Payments */

export const toPayable = (
  invoice: Pick<
    InvoiceRow,
    "id" | "invoice_reference" | "currency" | "balance_due" | "transaction_date"
  > & { customer_name?: string }
): Payable =>
  payable({
    id: invoice.id,
    reference: invoice.invoice_reference,
    party: invoice.customer_name,
    currency: invoice.currency,
    balance: invoice.balance_due,
    date: invoice.transaction_date,
  });

/**
 * Invoices with something left to pay. One that is paid can still get another
 * payment on purpose, from its own page.
 */
export async function searchPayable(
  search: string,
  signal: AbortSignal,
  customerId?: string
): Promise<Payable[]> {
  const { items } = await apiGet<{ items: InvoiceRow[] }>(
    "invoices",
    { search, customerId, statuses: UNPAID.invoice, per_page: 20 },
    signal
  );
  return items.map(toPayable);
}

export const recordPayment = (invoiceId: string, payment: NewPayment) => apiSend<Payment>("POST", `invoices/${invoiceId}/payments`, payment);

/** Take back a payment recorded by mistake. It stays in the history. */
export const voidPayment = (
  invoiceId: string,
  paymentId: string,
  reason: string
) =>
  apiSend<Invoice>("POST", `invoices/${invoiceId}/payments/${paymentId}/void`, {
    reason,
  } satisfies Schema<"PaymentVoid">);

export const getPaymentTotals = (
  query: Readonly<Record<string, string | undefined>>,
  signal?: AbortSignal
) => apiGet<PaymentTotal[]>("invoices/payments/totals", query, signal);
