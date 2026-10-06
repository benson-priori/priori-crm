/**
 * Products API service.
 *
 * Response types come from the generated OpenAPI contract (`@/lib/apiTypes`),
 * as in `vendorApi.ts`; the request payload stays hand-written as the
 * camelCase transport shape the API maps onto its snake_case fields.
 *
 * Money arrives as decimal strings and is shown as returned: the derived
 * columns (`usd_per_seat_year`, `usd_ten_seat_arr`) are the server's, never
 * computed in the browser.
 */

import { apiDelete, apiGet, apiPost, apiPut, flattenPaginated } from "@/lib/api";
import type { Schema } from "@/lib/apiTypes";
import type { PaginatedApiResponse } from "@/lib/types";

// Response contracts (generated from the FastAPI OpenAPI schema).
export type Product = Schema<"ProductResponse">;
export type ProductStatus = Schema<"ProductStatus">;
export type ProductStatusCounts = Schema<"ProductStatusCounts">;

export interface PaginatedProducts {
  items: Product[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
}

/** Request payload: camelCase transport shape the API maps onto its fields. */
export interface ProductPayload {
  name: string;
  description: string | null;
  usdPerSeatMonth: string;
}

export async function getProducts(params?: {
  status?: ProductStatus | "all";
  search?: string;
  page?: number;
  per_page?: number;
}): Promise<PaginatedProducts> {
  const raw = await apiGet<PaginatedApiResponse<Product>>("products", params);
  return flattenPaginated(raw);
}

export function getProductCounts(search?: string) {
  return apiGet<ProductStatusCounts>("products/counts", search ? { search } : undefined);
}

export function getProduct(id: string) {
  return apiGet<Product>(`products/${id}`);
}

export function createProduct(data: ProductPayload) {
  return apiPost<Product>("products", data);
}

export function updateProduct(id: string, expectedVersion: number, data: ProductPayload) {
  return apiPut<Product>(`products/${id}?expectedVersion=${expectedVersion}`, data);
}

export function activateProduct(id: string) {
  return apiPost<Product>(`products/${id}/activate`, {});
}

export function deactivateProduct(id: string) {
  return apiPost<Product>(`products/${id}/deactivate`, {});
}

/** `productIds` must name every product of the catalogue, in the new order. */
export function reorderProducts(productIds: string[]) {
  return apiPut<Product[]>("products/order", { productIds });
}

export function deleteProduct(id: string) {
  return apiDelete<void>(`products/${id}`);
}
