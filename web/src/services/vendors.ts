/** Vendors: who the organisation buys from. */
import type { Choice } from "@/components/ui/Combobox";
import { apiGet, apiSend } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Vendor = Schema<"VendorResponse">;
export type VendorRow =
  Schema<"app__modules__vendors__schemas__VendorSummary">;
export type VendorCounts = Schema<"VendorStatusCounts">;

export const getVendor = (id: string, signal?: AbortSignal) =>
  apiGet<Vendor>(`vendors/${id}`, undefined, signal);

export const getVendorCounts = (signal?: AbortSignal) =>
  apiGet<VendorCounts>("vendors/counts", undefined, signal);

const listVendors = async (
  query: Record<string, string | number>,
  signal: AbortSignal
): Promise<Choice[]> => {
  const { items } = await apiGet<{ items: VendorRow[] }>(
    "vendors",
    query,
    signal
  );
  return items.map(({ id, vendor_name, vendor_code, currency }) => ({
    id,
    label: vendor_name,
    detail: [vendor_code, currency].filter(Boolean).join(" · "),
  }));
};

/** The active ones, for something new. */
export const searchVendors = (search: string, signal: AbortSignal) =>
  listVendors({ search, status: "active", per_page: 20 }, signal);

/** All of them, for narrowing a list to one. */
export const searchAllVendors = (search: string, signal: AbortSignal) =>
  listVendors({ search, per_page: 20 }, signal);

export const createVendor = (vendor: Schema<"VendorCreate">) =>
  apiSend<Vendor>("POST", "vendors", vendor);

/** `version` is the one that was loaded, so nobody's change is overwritten. */
export const updateVendor = (
  id: string,
  version: number,
  changes: Schema<"VendorUpdate">
) =>
  apiSend<Vendor>("PUT", `vendors/${id}`, changes, {
    expectedVersion: version,
  });

export const activateVendor = (id: string) =>
  apiSend<Vendor>("POST", `vendors/${id}/activate`);

export const deactivateVendor = (id: string) =>
  apiSend<Vendor>("POST", `vendors/${id}/deactivate`);

/** Only one that never had an order or an expense. */
export const deleteVendor = (id: string) =>
  apiSend<unknown>("DELETE", `vendors/${id}`);
