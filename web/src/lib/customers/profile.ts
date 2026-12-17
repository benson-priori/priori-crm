/** How a customer is billed in one currency, as a form. */
import { z } from "zod";

import { decimal, plainDecimal } from "../numbers.ts";
import { PAYMENT_TERMS, TAX_TREATMENTS } from "../settings/values.ts";

export const billingSchema = z.object({
  paymentTerms: z.enum(PAYMENT_TERMS, "Choose the payment terms."),
  taxTreatment: z.enum(TAX_TREATMENTS, "Choose the tax."),
  creditLimit: decimal({ places: 2 }),
});

export type BillingForm = z.input<typeof billingSchema>;

/** The API types the terms as plain text; the schema checks them on saving. */
export const billingToForm = (profile: {
  payment_terms: string;
  tax_treatment: string;
  credit_limit: string;
}): BillingForm => ({
  paymentTerms: profile.payment_terms as BillingForm["paymentTerms"],
  taxTreatment: profile.tax_treatment as BillingForm["taxTreatment"],
  creditLimit: plainDecimal(profile.credit_limit),
});
