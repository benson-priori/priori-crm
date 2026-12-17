/**
 * The form of a quote, an invoice or an order: what it holds, what it
 * accepts, and what it sends. Who it is for is the "party": a customer or a
 * vendor.
 */
import { z } from "zod";

import { addDays } from "../formats.ts";
import { camelPath } from "../forms.ts";
import {
  decimal,
  optionalDecimal,
  parseDecimal,
  plainDecimal,
} from "../numbers.ts";
import { orNull } from "../settings/changes.ts";
import type { TaxType } from "./tax.ts";

const PERCENT = { places: 2, digits: 3, max: 100 };
const MONEY = { places: 2 };

const text = (most: number) =>
  z.string().max(most, `Use at most ${most} characters.`).transform(orNull);

const day = (missing: string) => z.string().min(1, missing);

const line = z.object({
  productId: z.string(),
  itemName: z
    .string()
    .trim()
    .min(1, "Say what this line is for.")
    .max(500, "Use at most 500 characters."),
  description: z.string().trim().max(1000, "Use at most 1000 characters."),
  quantity: decimal({ places: 2, digits: 8, positive: true }),
  unitPrice: decimal(MONEY),
  taxType: z.string(),
});

export interface DocumentWords {
  /** "Choose a customer." */
  missingParty: string;
  /** "The due date cannot be before the invoice date." */
  dueTooEarly: string;
  /** The second date can stay empty, as the delivery date of an order. */
  dueOptional?: boolean;
}

export const documentSchema = ({
  missingParty,
  dueTooEarly,
  dueOptional = false,
}: DocumentWords) =>
  z
    .object({
      partyId: z.string().min(1, missingParty),
      currency: z.string().min(1, "Choose a currency."),
      date: day("Enter the date."),
      dueDate: dueOptional ? z.string() : day("Enter the date."),
      reference: text(100),
      exchangeRate: optionalDecimal({ places: 6, digits: 8, positive: true }),
      discountType: z.enum(["percentage", "amount"]),
      discount: z.string(),
      documentVat: z.boolean(),
      notes: text(5000),
      terms: text(2000),
      lines: z.array(line).min(1, "Add at least one line."),
    })
    .superRefine((form, context) => {
      if (form.date && form.dueDate && form.dueDate < form.date) {
        context.addIssue({
          code: "custom",
          path: ["dueDate"],
          message: dueTooEarly,
        });
      }
    })
    .transform((form, context) => {
      const rules = form.discountType === "percentage" ? PERCENT : MONEY;
      const read = optionalDecimal(rules).safeParse(form.discount);
      for (const { message } of read.error?.issues ?? []) {
        context.addIssue({ code: "custom", path: ["discount"], message });
      }
      const discount = read.data ?? null;
      return {
        ...form,
        discount: discount && Number(discount) > 0 ? discount : null,
      };
    });

type DocumentSchema = ReturnType<typeof documentSchema>;
export type DocumentForm = z.input<DocumentSchema>;
export type DocumentValues = z.output<DocumentSchema>;
export type LineForm = DocumentForm["lines"][number];

export const newLine = (taxType: TaxType): LineForm => ({
  productId: "",
  itemName: "",
  description: "",
  quantity: "1",
  unitPrice: "",
  taxType,
});

/** An empty form, with the dates and terms the organisation starts with. */
export const newDocument = ({
  today,
  days,
  terms,
  currency,
  tax,
}: {
  today: string;
  days: number;
  terms: string | null;
  currency: string;
  tax: TaxType;
}): DocumentForm => ({
  partyId: "",
  currency,
  date: today,
  dueDate: addDays(today, days),
  reference: "",
  exchangeRate: "",
  discountType: "percentage",
  discount: "",
  documentVat: false,
  notes: "",
  terms: terms ?? "",
  lines: [newLine(tax)],
});

/** The parts every saved document has, whatever kind it is. */
export interface SavedDocument {
  currency: string;
  discount_type?: string | null;
  discount_amount?: string | null;
  discount_percentage?: string | null;
  vat_enabled: boolean;
  vat_rate?: string | null;
  notes?: string | null;
  terms_and_conditions?: string | null;
  line_items?: readonly {
    product_id?: string | null;
    item_name: string;
    description: string;
    quantity: string;
    unit_price: string;
    tax_type: string;
  }[];
}

export function documentToForm(
  saved: SavedDocument,
  own: Pick<DocumentForm, "partyId" | "date" | "dueDate" | "reference">
): DocumentForm {
  // Purchases have no type: their discount is always a percentage. On a sale
  // the type is null when there is no discount.
  const fixed = saved.discount_type === "amount";
  const discount = fixed ? saved.discount_amount : saved.discount_percentage;
  return {
    ...own,
    currency: saved.currency,
    exchangeRate: "",
    discountType: fixed ? "amount" : "percentage",
    discount:
      saved.discount_type !== null && discount ? plainDecimal(discount) : "",
    documentVat: saved.vat_enabled,
    notes: saved.notes ?? "",
    terms: saved.terms_and_conditions ?? "",
    lines: (saved.line_items ?? []).map((item) => ({
      productId: item.product_id ?? "",
      itemName: item.item_name,
      description: item.description,
      quantity: plainDecimal(item.quantity),
      unitPrice: item.unit_price,
      taxType: item.tax_type,
    })),
  };
}

/** How a discount and VAT on the whole document are sent. */
const pricing = (
  {
    discountType,
    documentVat,
  }: Pick<DocumentForm, "discountType" | "documentVat">,
  discount: string | null,
  vatRate: string | null
) => ({
  discountType: discount ? discountType : null,
  discountAmount: discountType === "amount" ? discount : null,
  discountPercentage: discountType === "percentage" ? discount : null,
  // Always said: left out, the organisation's own VAT would be added.
  vatEnabled: documentVat,
  vatRate: documentVat ? vatRate : null,
});

/**
 * The parts every kind of document sends under the same name. What was
 * cleared is sent as null, or the API would keep it. `vatRate` is the rate
 * of a saved document with VAT on the whole of it.
 */
export const documentBody = (
  values: DocumentValues,
  vatRate: string | null
) => ({
  currency: values.currency,
  notes: values.notes,
  termsAndConditions: values.terms,
  ...pricing(values, values.discount, vatRate),
  lineItems: values.lines.map(({ productId, taxType, ...item }) => ({
    ...item,
    taxType: taxType as TaxType,
    productId: productId || null,
  })),
});

/**
 * The parts a purchase order sends. Its currency is always the vendor's, a
 * discount is a percentage, and lines are not from the catalogue.
 */
export const purchaseBody = (
  values: DocumentValues,
  vatRate: string | null
) => ({
  notes: values.notes,
  termsAndConditions: values.terms,
  discountPercentage: values.discount,
  // Always said: left out, the organisation's own VAT would be added.
  vatEnabled: values.documentVat,
  vatRate: values.documentVat ? vatRate : null,
  lineItems: values.lines.map(
    ({ itemName, description, quantity, unitPrice, taxType }) => ({
      itemName,
      description,
      quantity,
      unitPrice,
      taxType: taxType as TaxType,
    })
  ),
});

export interface Calculation {
  query: Record<string, string | boolean | undefined>;
  lines: {
    itemName: string;
    description: string;
    quantity: string;
    unitPrice: string;
    taxType: string;
  }[];
  /** Which line of the form each of them is. */
  places: number[];
}

/**
 * What to ask the API to add up while someone is still typing: the lines
 * that have a quantity and a price. Null when there are none.
 */
export function toCalculation(
  form: Pick<
    DocumentForm,
    "date" | "lines" | "discount" | "discountType" | "documentVat"
  >,
  vatRate: string | null
): Calculation | null {
  const lines: Calculation["lines"] = [];
  const places: number[] = [];
  form.lines.forEach(({ itemName, quantity, unitPrice, taxType }, place) => {
    const count = decimal({ places: 2, digits: 8, positive: true }).safeParse(
      quantity
    );
    const price = decimal(MONEY).safeParse(unitPrice);
    if (!count.success || !price.success) return;
    places.push(place);
    lines.push({
      itemName: itemName.trim().slice(0, 500) || "Item",
      description: "",
      quantity: count.data,
      unitPrice: price.data,
      taxType,
    });
  });
  if (lines.length === 0) return null;
  const rules = form.discountType === "percentage" ? PERCENT : MONEY;
  const typed = optionalDecimal(rules).safeParse(form.discount);
  const price = pricing(form, (typed.success && typed.data) || null, vatRate);
  return {
    lines,
    places,
    query: {
      transactionDate: form.date || undefined,
      discount_type: price.discountType ?? undefined,
      discount_amount: price.discountAmount ?? undefined,
      discount_percentage: price.discountPercentage ?? undefined,
      vatEnabled: price.vatEnabled,
      vatRate: price.vatRate ?? undefined,
    },
  };
}

/** Whether a line has nothing typed in it yet. */
export const isBlankLine = (item: LineForm): boolean =>
  !item.itemName.trim() &&
  !item.description.trim() &&
  !parseDecimal(item.unitPrice);

const FORM_NAMES: Record<string, string> = {
  customerId: "partyId",
  vendorId: "partyId",
  transactionDate: "date",
  orderDate: "date",
  deliveryDate: "dueDate",
  vendorReference: "reference",
  lineItems: "lines",
  termsAndConditions: "terms",
  rfqNumber: "reference",
  rfqRfpNumber: "reference",
  discountAmount: "discount",
  discountPercentage: "discount",
};

/** The API's "line_items.0.unit_price" is the form's "lines.0.unitPrice". */
export const documentField = (path: string): string =>
  camelPath(path)
    .split(".")
    .map((part) => FORM_NAMES[part] ?? part)
    .join(".");
