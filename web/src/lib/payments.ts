/** Recording a payment: the methods, and what the form accepts. */
import { z } from "zod";

import { DATE_FILTERS } from "./filters.ts";
import { decimal } from "./numbers.ts";
import type { Schema } from "./schema.ts";
import type { Option } from "./settings/options.ts";
import { orNull } from "./settings/changes.ts";

type Method = Schema<"PaymentMethod">;

const LABELS: Record<Method, string> = {
  bank_transfer: "Bank transfer",
  mobile_money: "Mobile money",
  cash: "Cash",
  check: "Cheque",
  card: "Card",
  other: "Other",
};

export const PAYMENT_METHODS: readonly Option[] = Object.entries(LABELS).map(
  ([value, label]) => ({ value, label })
);

/** What a list of payments can be narrowed by. */
export const PAYMENT_FILTERS = ["state", "currency", "method", ...DATE_FILTERS];

export const methodLabel = (method: string): string =>
  LABELS[method as Method] ?? method;

/**
 * `noun` is what is paid, such as "invoice". `from` is its date and `today`
 * the organisation's.
 */
export const paymentSchema = (
  noun: string,
  from: string | undefined,
  today: string
) =>
  z
    .object({
      documentId: z.string().min(1, `Choose an ${noun}.`),
      amount: decimal({ places: 2, positive: true }),
      paymentDate: z
        .string()
        .min(1, "Enter the date.")
        .refine((date) => date <= today, "The date cannot be in the future.")
        .refine((date) => !from || date >= from, {
          message: `The date cannot be before the ${noun}'s own date.`,
        }),
      paymentMethod: z.enum(Object.keys(LABELS) as [Method, ...Method[]]),
      reference: z
        .string()
        .max(200, "Use at most 200 characters.")
        .transform(orNull),
      notes: z
        .string()
        .max(1000, "Use at most 1000 characters.")
        .transform(orNull),
    })
    .superRefine(({ paymentMethod, reference }, context) => {
      if (paymentMethod === "cash" || reference) return;
      context.addIssue({
        code: "custom",
        path: ["reference"],
        message: "Enter the reference. Only cash can go without.",
      });
    });

export type PaymentForm = z.input<ReturnType<typeof paymentSchema>>;
