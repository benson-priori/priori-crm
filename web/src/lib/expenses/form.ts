/** The expense form: one amount and its tax, not a list of lines. */
import { z } from "zod";

import type { TaxType } from "../documents/tax.ts";
import { camelPath } from "../forms.ts";
import { decimal, isZero, optionalDecimal, plainDecimal } from "../numbers.ts";
import type { Schema } from "../schema.ts";
import { changedFields, orNull } from "../settings/changes.ts";
import { PURCHASE_CATEGORIES } from "../settings/values.ts";
import { toCategory } from "../vendors/form.ts";

const MONEY = { places: 2, positive: true };

const text = (most: number) =>
  z
    .string()
    .trim()
    .max(most, `Use at most ${most} characters.`)
    .transform(orNull);

/** `today` is the organisation's date. */
export const expenseSchema = (
  today: string,
  {
    isNew,
    fixedAmount = false,
  }: {
    isNew: boolean;
    /** It has several lines, or bills an order: the amount is not typed. */
    fixedAmount?: boolean;
  }
) =>
  z
    .object({
      partyId: z.string().min(1, "Choose a vendor."),
      category: z.enum(PURCHASE_CATEGORIES),
      description: z
        .string()
        .trim()
        .min(1, "Say what it was for.")
        .max(600, "Use at most 600 characters."),
      date: z
        .string()
        .min(1, "Enter the date.")
        .refine((date) => date <= today, "The date cannot be in the future."),
      // A new one without it follows the vendor's terms.
      dueDate: isNew ? z.string() : z.string().min(1, "Enter the date."),
      reference: text(100),
      amount: fixedAmount ? z.string() : decimal(MONEY),
      taxType: z.string(),
      exchangeRate: optionalDecimal({ places: 6, digits: 8, positive: true }),
      notes: text(5000),
      paid: z.boolean(),
      paymentMethod: z.string(),
      paymentReference: text(200),
    })
    .superRefine((form, context) => {
      if (form.date && form.dueDate && form.dueDate < form.date) {
        context.addIssue({
          code: "custom",
          path: ["dueDate"],
          message: "The due date cannot be before the expense date.",
        });
      }
      if (form.paid && form.paymentMethod !== "cash" && !form.paymentReference) {
        context.addIssue({
          code: "custom",
          path: ["paymentReference"],
          message: "Enter the reference. Only cash can go without.",
        });
      }
    });

type ExpenseSchema = ReturnType<typeof expenseSchema>;
export type ExpenseForm = z.input<ExpenseSchema>;
export type ExpenseValues = z.output<ExpenseSchema>;

export const newExpense = ({
  today,
  tax,
}: {
  today: string;
  tax: TaxType;
}): ExpenseForm => ({
  partyId: "",
  category: "Other",
  description: "",
  date: today,
  dueDate: "",
  reference: "",
  amount: "",
  taxType: tax,
  exchangeRate: "",
  notes: "",
  paid: false,
  paymentMethod: "bank_transfer",
  paymentReference: "",
});

type Saved = Schema<"ExpenseResponse">;

/**
 * Whether the form can show an expense as one amount. One from an order, or
 * with more to it than an amount and a tax, keeps its lines as they are.
 */
export function isOneAmount(
  expense: Pick<
    Saved,
    "purchase_order_id" | "discount_percentage" | "vat_enabled" | "line_items"
  >
): boolean {
  const [line, ...more] = expense.line_items ?? [];
  return (
    !expense.purchase_order_id &&
    !expense.vat_enabled &&
    isZero(expense.discount_percentage ?? "0") &&
    more.length === 0 &&
    line !== undefined &&
    plainDecimal(line.quantity) === "1" &&
    !line.description
  );
}

export function expenseToForm(expense: Saved): ExpenseForm {
  const line = isOneAmount(expense) ? expense.line_items?.[0] : undefined;
  return {
    partyId: expense.vendor_id,
    category: toCategory(expense.category),
    description: expense.description,
    date: expense.expense_date,
    dueDate: expense.due_date,
    reference: expense.vendor_reference ?? "",
    amount: line?.unit_price ?? "",
    taxType: line?.tax_type ?? "no_tax",
    exchangeRate: "",
    notes: expense.notes ?? "",
    paid: false,
    paymentMethod: "bank_transfer",
    paymentReference: "",
  };
}

/** The one line of an expense typed as one amount. */
export const expenseLine = (
  description: string,
  amount: string,
  taxType: string
) => ({
  itemName: description.slice(0, 500) || "Expense",
  description: "",
  quantity: "1",
  unitPrice: amount,
  taxType: taxType as TaxType,
});

const details = (values: ExpenseValues) => ({
  vendorId: values.partyId,
  category: values.category,
  description: values.description,
  expenseDate: values.date,
  dueDate: values.dueDate || null,
  vendorReference: values.reference,
  notes: values.notes,
});

const lines = ({ description, amount, taxType }: ExpenseValues) => [
  expenseLine(description, amount, taxType),
];

/** A new expense. "Already paid" makes a payment of all of it on its date. */
export const expenseBody = (values: ExpenseValues, currency: string) => ({
  ...details(values),
  currency,
  lineItems: lines(values),
  isRecurring: false,
  vatEnabled: false,
  exchangeRate: currency === "KES" ? null : values.exchangeRate,
  payment: values.paid
    ? {
        paymentMethod: values.paymentMethod as Schema<"PaymentMethod">,
        reference: values.paymentReference,
      }
    : null,
});

/** Only what changed, so an expense from an order keeps its lines. */
export function expenseChanges(expense: Saved, values: ExpenseValues) {
  const before = expenseToForm(expense);
  const body = (from: ExpenseValues) => ({
    ...details(from),
    ...(isOneAmount(expense) && { lineItems: lines(from) }),
  });
  // "85000" and "85000.00" are the same amount.
  const amount =
    Number(values.amount) === Number(before.amount)
      ? before.amount
      : values.amount;
  return changedFields(
    body({
      ...before,
      reference: orNull(before.reference),
      notes: orNull(before.notes),
      exchangeRate: null,
      paymentReference: null,
    }),
    body({ ...values, amount })
  );
}

const FORM_NAMES: Record<string, string> = {
  vendorId: "partyId",
  expenseDate: "date",
  vendorReference: "reference",
  "payment.reference": "paymentReference",
  "payment.paymentMethod": "paymentMethod",
  "lineItems.0.unitPrice": "amount",
  "lineItems.0.taxType": "taxType",
};

/** The API's "line_items.0.unit_price" is the form's "amount". */
export function expenseField(path: string): string {
  const name = camelPath(path);
  return FORM_NAMES[name] ?? name;
}
