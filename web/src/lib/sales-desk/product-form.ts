/** The product form: what it holds, accepts and sends. */
import { z } from "zod";

import { decimal, optionalDecimal, plainDecimal } from "../numbers.ts";
import type { Schema } from "../schema.ts";
import type { Option } from "../settings/options.ts";
import { optionalText, requiredText } from "../texts.ts";

type Product = Schema<"ProductResponse">;

/** Every product has a price in it. The other currencies follow from it. */
export const LIST_CURRENCY = "USD";

export const PRODUCT_KINDS: readonly Option<Schema<"ProductKind">>[] = [
  { value: "seat", label: "Per user, per month" },
  { value: "service", label: "Once, per unit" },
];

const PRICE = { places: 2, digits: 10, positive: true };

export const productSchema = z.object({
  name: requiredText(120, "Enter the name."),
  category: z
    .string()
    .trim()
    .max(60, "Use at most 60 characters.")
    .transform((value) => value || "Other"),
  kind: z.enum(["seat", "service"]),
  usdPrice: decimal(PRICE),
  prices: z.record(z.string(), optionalDecimal(PRICE)),
  description: optionalText({ most: 500 }),
});

export type ProductForm = z.input<typeof productSchema>;
export type ProductValues = z.output<typeof productSchema>;

/** The other currencies that can have a fixed price. */
export const priceCurrencies = (enabled: readonly string[]): string[] =>
  enabled.filter((code) => code !== LIST_CURRENCY);

export function productToForm(
  product: Product | undefined,
  enabled: readonly string[]
): ProductForm {
  const fixed = new Map(
    product?.price_list
      .filter((entry) => entry.fixed)
      .map(({ currency, price }) => [currency, plainDecimal(price)])
  );
  return {
    name: product?.name ?? "",
    category: product?.category ?? "",
    kind: product?.kind ?? "seat",
    usdPrice: product ? plainDecimal(product.usd_price) : "",
    prices: Object.fromEntries(
      priceCurrencies(enabled).map((code) => [code, fixed.get(code) ?? ""])
    ),
    description: product?.description ?? "",
  };
}

/** A currency without a price of its own is left to the rate. */
export const toProduct = ({ prices, ...values }: ProductValues) =>
  ({
    ...values,
    prices: Object.entries(prices).flatMap(([currency, price]) =>
      price === null ? [] : [{ currency, price }]
    ),
  }) satisfies Schema<"ProductCreate">;
