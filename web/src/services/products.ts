/** The product catalogue. */
import type { Choice } from "@/components/ui/Combobox";
import { apiGet } from "@/lib/api";
import { formatMoney } from "@/lib/formats";
import type { Schema } from "@/lib/schema";

export interface ProductChoice extends Choice {
  description: string;
  /** Its list price in the currency that was asked for. */
  price: string | undefined;
}

/** Products on sale, with their price in one currency. */
export async function searchProducts(
  search: string,
  currency: string,
  signal: AbortSignal
): Promise<ProductChoice[]> {
  const { items } = await apiGet<{ items: Schema<"ProductResponse">[] }>(
    "products",
    { search, status: "active", per_page: 8 },
    signal
  );
  return items.map(({ id, name, description, price_list }) => {
    const price = price_list.find(
      (entry) => entry.currency === currency
    )?.price;
    return {
      id,
      label: name,
      detail: price && formatMoney(price, currency),
      description: description ?? "",
      price,
    };
  });
}
