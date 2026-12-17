/** The form of the currency list: one entry each, with its rate in shillings. */
import { z } from "zod";

import { optionalDecimal, plainDecimal } from "../numbers.ts";
import { billing, checkPart, date, rate } from "./schemas.ts";
import type { BillingDefaults, SettingsValue } from "./values.ts";

/** Their rate and billing defaults are in "Money and tax". */
export const isBuiltInCurrency = (code: string): boolean =>
  code === "KES" || code === "USD";

const currency = z
  .object({
    code: z.string(),
    enabled: z.boolean(),
    kesRate: optionalDecimal(rate),
    ownBilling: z.boolean(),
    // Checked below, and only when it counts.
    billing: z.custom<z.input<typeof billing>>(),
  })
  .transform(({ code, enabled, kesRate, ownBilling, billing: own }, context) => {
    if (isBuiltInCurrency(code)) {
      return { code, enabled, kesRate: null, billing: null };
    }
    if (kesRate === null) {
      context.addIssue({
        code: "custom",
        path: ["kesRate"],
        message: `Enter how many Kenyan shillings one ${code} is worth.`,
      });
    }
    return {
      code,
      enabled,
      kesRate,
      billing: ownBilling ? checkPart(billing, own, context, "billing") : null,
    };
  });

export const currenciesSchema = z.object({
  currencies: z.array(currency),
  ratesAsOf: date,
});

export type CurrenciesInput = z.input<typeof currenciesSchema>;

/** A currency as the form edits it. Without billing defaults of its own it shows `fallback`. */
export function currencyEntry(
  entry: SettingsValue<"currencies">["currencies"][number],
  fallback: BillingDefaults
): CurrenciesInput["currencies"][number] {
  const { code, enabled, kesRate, billing: own } = entry;
  return {
    code,
    enabled,
    kesRate: plainDecimal(kesRate ?? ""),
    ownBilling: own !== null,
    billing: {
      paymentTerms: (own ?? fallback).paymentTerms,
      taxTreatment: (own ?? fallback).taxTreatment,
      creditLimit: plainDecimal(own?.creditLimit ?? ""),
    },
  };
}
