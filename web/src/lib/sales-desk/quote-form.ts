/** The form of a Sales Desk quote, and what it asks the API. */
import { z } from "zod";

import { decimalOrZero, plainDecimal, whole } from "../numbers.ts";
import type { Schema } from "../schema.ts";
import { optionalText, requiredDate } from "../texts.ts";

const MOST_LINES = 50;

const lineSchema = z.object({
  productId: z.string().min(1, "Choose a product."),
  /** What the catalogue calls it, and whether it is billed more than once. */
  productName: z.string(),
  kind: z.enum(["seat", "service"]),
  quantity: whole({ min: 1, max: 1_000_000 }),
  billing: z.enum(["annual", "monthly", "once"]),
  discount: decimalOrZero({ places: 2, max: 100 }),
});

export const salesQuoteSchema = z.object({
  dealId: z.string().min(1, "Choose a deal."),
  currency: z.string().min(1, "Choose a currency."),
  validUntil: requiredDate(),
  lines: z
    .array(lineSchema)
    .min(1, "Add a product.")
    .max(MOST_LINES, `Use at most ${MOST_LINES} lines.`),
  notes: optionalText({ most: 5000 }),
  updateDealValue: z.boolean(),
});

export type SalesQuoteForm = z.input<typeof salesQuoteSchema>;
export type SalesQuoteValues = z.output<typeof salesQuoteSchema>;
export type SalesQuoteLineForm = SalesQuoteForm["lines"][number];

export const newSalesLine = (): SalesQuoteLineForm => ({
  productId: "",
  productName: "",
  kind: "seat",
  quantity: "1",
  billing: "annual",
  discount: "",
});

export const newSalesQuote = (from: {
  dealId: string;
  currency: string;
  validUntil: string;
}): SalesQuoteForm => ({
  ...from,
  lines: [newSalesLine()],
  notes: "",
  updateDealValue: true,
});

export const salesQuoteToForm = (
  quote: Schema<"SalesQuoteResponse">
): SalesQuoteForm => ({
  dealId: quote.deal.id,
  currency: quote.currency,
  validUntil: quote.valid_until,
  lines: quote.lines.map((line) => ({
    productId: line.product_id,
    productName: line.product_name,
    kind: line.kind,
    quantity: String(line.quantity),
    billing: line.billing,
    discount: Number(line.discount_pct) ? plainDecimal(line.discount_pct) : "",
  })),
  notes: quote.notes ?? "",
  updateDealValue: true,
});

type Line = Schema<"SalesQuoteLineInput">;

/** A service is charged once, whatever the line said before. */
const toLine = (line: z.output<typeof lineSchema>): Line => ({
  productId: line.productId,
  quantity: line.quantity,
  billing:
    line.kind === "service"
      ? "once"
      : line.billing === "once"
        ? "annual"
        : line.billing,
  discountPct: line.discount,
});

/** All but the deal, which a saved quote keeps. */
export const toSalesQuote = (
  values: SalesQuoteValues
): Schema<"SalesQuoteSave"> => ({
  currency: values.currency as Schema<"SalesQuoteSave">["currency"],
  validUntil: values.validUntil,
  lines: values.lines.map(toLine),
  notes: values.notes,
  updateDealValue: values.updateDealValue,
});

export interface PreviewAsked {
  body: Schema<"SalesQuotePreviewRequest">;
  /** Where in the form each line that is asked about is. */
  places: number[];
}

/** The lines that can be priced already. One half typed waits its turn. */
export function toPreview(
  { currency, lines }: Pick<SalesQuoteForm, "currency" | "lines">,
  quoteId: string | null
): PreviewAsked {
  const ready = lines.flatMap((line, place) => {
    const { data } = lineSchema.safeParse(line);
    return data ? [{ place, line: toLine(data) }] : [];
  });
  return {
    body: {
      currency: currency as Schema<"SalesQuotePreviewRequest">["currency"],
      lines: ready.map(({ line }) => line),
      quoteId,
    },
    places: ready.map(({ place }) => place),
  };
}
