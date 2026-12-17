/** Customers and how they are billed in each currency. */
import type { Choice } from "@/components/ui/Combobox";
import { apiGet, apiSend, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Customer = Schema<"CustomerResponse">;
export type CustomerRow = Schema<"CustomerListItem">;
export type CustomerDetail = Schema<"CustomerDetailResponse">;
export type BillingProfile = Schema<"BillingProfileResponse">;
export type CustomerCounts = Schema<"CustomerStatusCounts">;
export type DeleteCheck = Schema<"CustomerDeleteCheckResponse">;

/** The name on documents: the company, or the person. */
export const customerName = (customer: Customer): string =>
  customer.customer_type === "business" && customer.company_name
    ? customer.company_name
    : `${customer.first_name ?? ""} ${customer.last_name ?? ""}`.trim();

export const getCustomer = (id: string, signal?: AbortSignal) =>
  apiGet<CustomerDetail>(`customers/${id}`, undefined, signal);

export const getCustomerCounts = (signal?: AbortSignal) =>
  apiGet<CustomerCounts>("customers/counts", undefined, signal);

const listCustomers = async (
  query: Query,
  signal: AbortSignal
): Promise<Choice[]> => {
  const { items } = await apiGet<{ items: CustomerRow[] }>(
    "customers",
    query,
    signal
  );
  return items.map(({ id, display_name, customer_code, email }) => ({
    id,
    label: display_name,
    detail: [customer_code, email].filter(Boolean).join(" · "),
  }));
};

export const searchCustomers = (search: string, signal: AbortSignal) =>
  listCustomers({ search, status: "active", per_page: 20 }, signal);

/** All of them, for narrowing a report to one. */
export const searchAllCustomers = (search: string, signal: AbortSignal) =>
  listCustomers({ search, per_page: 20 }, signal);

export const createCustomer = (customer: Schema<"CustomerCreate">) =>
  apiSend<Customer>("POST", "customers", customer);

/** `version` is the one that was loaded, so nobody's change is overwritten. */
export const updateCustomer = (
  id: string,
  version: number,
  changes: Schema<"CustomerUpdate">
) =>
  apiSend<Customer>("PUT", `customers/${id}`, changes, {
    expectedVersion: version,
  });

export const activateCustomer = (id: string) =>
  apiSend<Customer>("POST", `customers/${id}/activate`);

/** `force` also when they still owe something. */
export const deactivateCustomer = (id: string, force = false) =>
  apiSend<Customer>("POST", `customers/${id}/deactivate`, undefined, { force });

export const getDeleteCheck = (id: string, signal?: AbortSignal) =>
  apiGet<DeleteCheck>(`customers/${id}/delete-check`, undefined, signal);

/** Out of the lists with its documents kept, or gone for good. */
export const deleteCustomer = (
  id: string,
  { forGood = false, force = false } = {}
) =>
  apiSend<unknown>("DELETE", `customers/${id}`, undefined, {
    hard_delete: forGood,
    force,
  });

export const addBillingProfile = (
  id: string,
  profile: Schema<"BillingProfileCreate">
) => apiSend<BillingProfile>("POST", `customers/${id}/profiles`, profile);

export const updateBillingProfile = (
  id: string,
  { currency, version }: Pick<BillingProfile, "currency" | "version">,
  changes: Schema<"BillingProfileUpdate">
) =>
  apiSend<BillingProfile>(
    "PATCH",
    `customers/${id}/profiles/${currency}`,
    changes,
    {
      expectedVersion: version,
    }
  );

/** Record that accounting has this customer's billing details. */
export const syncBillingProfile = (id: string, currency: string) =>
  apiSend<BillingProfile>("POST", `customers/${id}/profiles/${currency}/sync`);
