/** The product catalogue. */
import type { Choice } from "@/components/ui/Combobox";
import { apiGet, apiSend, type Query } from "@/lib/api";
import { formatMoney } from "@/lib/formats";
import type { Schema } from "@/lib/schema";

export type Product = Schema<"ProductResponse">;
export type ProductCounts = Schema<"ProductStatusCounts">;

/** The API keeps no more than this many. */
export const MOST_PRODUCTS = 100;

export const getProductCounts = (query: Query, signal?: AbortSignal) =>
  apiGet<ProductCounts>("products/counts", query, signal);

export const getProduct = (id: string, signal?: AbortSignal) =>
  apiGet<Product>(`products/${id}`, undefined, signal);

/** The whole catalogue, in its order. */
export const getAllProducts = async (signal?: AbortSignal) =>
  (
    await apiGet<{ items: Product[] }>(
      "products",
      { per_page: MOST_PRODUCTS },
      signal
    )
  ).items;

export const createProduct = (product: Schema<"ProductCreate">) =>
  apiSend<Product>("POST", "products", product);

export const updateProduct = (
  { id, version }: Pick<Product, "id" | "version">,
  product: Schema<"ProductUpdate">
) =>
  apiSend<Product>("PUT", `products/${id}`, product, {
    expectedVersion: version,
  });

export const setProductActive = (id: string, active: boolean) =>
  apiSend<Product>(
    "POST",
    `products/${id}/${active ? "activate" : "deactivate"}`
  );

export const deleteProduct = (id: string) =>
  apiSend<unknown>("DELETE", `products/${id}`);

export const orderProducts = (productIds: string[]) =>
  apiSend<unknown>("PUT", "products/order", {
    productIds,
  } satisfies Schema<"ProductOrder">);

export interface ProductChoice extends Choice {
  description: string;
  kind: Product["kind"];
  /** Its list price in the currency that was asked for. */
  price: string | undefined;
}

/** Products on sale, with their price in one currency. */
export async function searchProducts(
  search: string,
  currency: string,
  signal: AbortSignal
): Promise<ProductChoice[]> {
  const { items } = await apiGet<{ items: Product[] }>(
    "products",
    { search, status: "active", per_page: 8 },
    signal
  );
  return items.map(({ id, name, description, kind, price_list }) => {
    const price = price_list.find(
      (entry) => entry.currency === currency
    )?.price;
    return {
      id,
      label: name,
      detail: price && formatMoney(price, currency),
      description: description ?? "",
      kind,
      price,
    };
  });
}
