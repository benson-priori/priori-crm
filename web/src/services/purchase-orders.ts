/** Purchase orders. One is a promise to buy: what is owed is on its expenses. */
import { apiGet, apiSend, type Query } from "@/lib/api";
import { purchaseBody, type DocumentValues } from "@/lib/documents/form";
import type { Schema } from "@/lib/schema";
import type { Expense } from "@/services/expenses";

export type PurchaseOrder = Schema<"PurchaseOrderResponse">;
export type PurchaseOrderRow = Schema<"PurchaseOrderSummary">;
export type PurchaseOrderCounts = Schema<"PurchaseOrderStatusCounts">;
export type PurchaseOrderTotals = Schema<"PurchaseOrderTotals">;

type Versioned = Pick<PurchaseOrder, "id" | "version">;

const body = (values: DocumentValues, vatRate: string | null) => ({
  ...purchaseBody(values, vatRate),
  vendorId: values.partyId,
  orderDate: values.date,
  deliveryDate: values.dueDate || null,
  vendorReference: values.reference,
});

export const getPurchaseOrder = (id: string, signal?: AbortSignal) =>
  apiGet<PurchaseOrder>(`purchase-orders/${id}`, undefined, signal);

export const getPurchaseOrderCounts = (query: Query, signal?: AbortSignal) =>
  apiGet<PurchaseOrderCounts>("purchase-orders/counts", query, signal);

export const getPurchaseOrderTotals = (query: Query, signal?: AbortSignal) =>
  apiGet<PurchaseOrderTotals[]>("purchase-orders/totals", query, signal);

export const createPurchaseOrder = (values: DocumentValues) =>
  apiSend<PurchaseOrder>(
    "POST",
    "purchase-orders",
    body(values, null) satisfies Schema<"PurchaseOrderCreate">
  );

export const updatePurchaseOrder = (
  order: PurchaseOrder,
  values: DocumentValues
) =>
  apiSend<PurchaseOrder>(
    "PUT",
    `purchase-orders/${order.id}`,
    body(values, order.vat_rate ?? null) satisfies Schema<"PurchaseOrderUpdate">,
    { expectedVersion: order.version }
  );

/**
 * Move an order on. The version is the one on the screen: an order changed
 * since is refused, never approved or received unseen.
 */
const step = <T = PurchaseOrder>(
  { id, version }: Versioned,
  name: string,
  details?: unknown
) =>
  apiSend<T>("POST", `purchase-orders/${id}/${name}`, details, {
    expectedVersion: version,
  });

export const submitPurchaseOrder = (order: Versioned) => step(order, "submit");
export const approvePurchaseOrder = (order: Versioned) =>
  step(order, "approve");
/** Back to a draft, to be changed and submitted again. */
export const rejectPurchaseOrder = (order: Versioned) => step(order, "reject");
export const cancelPurchaseOrder = (order: Versioned) => step(order, "cancel");

export const receivePurchaseOrder = (
  order: Versioned,
  receipt: Schema<"PurchaseOrderReceive">
) => step(order, "receive", receipt);

/** Makes an expense of what can be billed now. */
export const billPurchaseOrder = (
  order: Versioned,
  bill: Schema<"PurchaseOrderBill">
) => step<Expense>(order, "bill", bill);

export const markPurchaseOrderSent = (id: string) =>
  apiSend<PurchaseOrder>("POST", `purchase-orders/${id}/mark-as-sent`);

export const duplicatePurchaseOrder = (id: string) =>
  apiSend<Schema<"PurchaseOrderDuplicateResponse">>(
    "POST",
    `purchase-orders/${id}/duplicate`
  );

export const deletePurchaseOrder = (id: string) =>
  apiSend<undefined>("DELETE", `purchase-orders/${id}`);
