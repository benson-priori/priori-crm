/**
 * The organisation's settings, section by section (`GET /settings`).
 *
 * The contract leaves what is inside a section untyped, so it is checked
 * here. Decimals are text. What each field means is documented in
 * `api/app/modules/settings/sections.py`.
 */
import { z } from "zod";

import type { Schema } from "../schema.ts";

export const PAYMENT_TERMS = [
  "On receipt",
  "7 days",
  "14 days",
  "30 days",
  "45 days",
  "60 days",
] as const satisfies readonly Schema<"BillingPaymentTerms">[];

export const TAX_TREATMENTS = [
  "VAT 16%",
  "Zero-rated (export)",
  "Exempt",
] as const satisfies readonly Schema<"TaxTreatment">[];

export const PURCHASE_CATEGORIES = [
  "Software & licences",
  "Cloud & hosting",
  "Hardware",
  "Internet & telecoms",
  "Rent & utilities",
  "Professional fees",
  "Office supplies",
  "Travel",
  "Marketing",
  "Other",
] as const satisfies readonly Schema<"PurchaseCategory">[];

export const DEAL_STAGES = [
  { key: "activation", label: "Activation" },
  { key: "qualification", label: "Qualification" },
  { key: "proposal_quote", label: "Proposal & quote" },
  { key: "negotiation", label: "Negotiation" },
] as const satisfies readonly { key: Schema<"DealStage">; label: string }[];

const text = z.string().nullable();
const amounts = z.record(z.string(), z.string());

const billing = z.object({
  paymentTerms: z.enum(PAYMENT_TERMS),
  taxTreatment: z.enum(TAX_TREATMENTS),
  creditLimit: z.string(),
});

export const SECTION_VALUES = {
  branding: z.object({
    displayName: text,
    emailSenderName: text,
    emailFooter: text,
    supportEmail: text,
    termsUrl: text,
    privacyUrl: text,
    documentName: text,
    tagline: text,
  }),
  // The app colours are left alone: they colour the current app and emails.
  colours: z.object({
    primary: z.string(),
    secondary: z.string(),
    documentHeader: text,
    documentAccent: text,
  }),
  payments: z.object({
    mpesa: z
      .object({ paybill: z.string(), account: z.string(), name: text })
      .nullable(),
    bank: z
      .object({
        accountName: z.string(),
        accountNumber: z.string(),
        currency: z.string(),
        bankName: z.string(),
        branch: text,
        swiftCode: text,
      })
      .nullable(),
  }),
  locale: z.object({
    locale: z.string(),
    timeZone: z.string(),
    dateStyle: z.enum(["default", "day_month_year", "month_day_year", "numeric", "iso"]),
    currencyDisplay: z.enum(["default", "symbol", "code"]),
    allowLocaleOverride: z.boolean(),
    allowTimeZoneOverride: z.boolean(),
    clock: z.enum(["locale", "12h", "24h"]),
    firstDayOfWeek: z.enum(["monday", "sunday", "saturday"]),
    fiscalYearStartMonth: z.number(),
  }),
  money: z.object({
    kesPerUsd: z.string(),
    ratesAsOf: text,
    usdBilling: billing,
    kesBilling: billing,
    reportingCurrency: z.string(),
  }),
  currencies: z.object({
    currencies: z.array(
      z.object({
        code: z.string(),
        enabled: z.boolean(),
        kesRate: text,
        billing: billing.nullable(),
      })
    ),
    ratesAsOf: text,
  }),
  documents: z.object({
    invoiceDueDays: z.number(),
    quoteValidDays: z.number(),
    expenseDueDays: z.number(),
    invoicePrefix: z.string(),
    quotePrefix: z.string(),
    expensePrefix: z.string(),
    purchaseOrderPrefix: z.string(),
    invoiceTerms: text,
    quoteTerms: text,
    purchaseOrderTerms: text,
    invoiceMessage: text,
    quoteMessage: text,
    purchaseOrderMessage: text,
    jurisdiction: z.string(),
  }),
  reports: z.object({
    costOfSalesCategories: z.array(z.enum(PURCHASE_CATEGORIES)),
    startingCash: amounts,
  }),
  sales_desk: z.object({
    stageProbabilities: amounts,
    highValue: amounts,
    defaultRepQuota: amounts,
    repQuotas: z.record(z.string(), amounts),
    annualBillingDiscountPct: z.string(),
    onboardingTasks: z.array(z.string()),
    onboardingTemplateVersion: z.number(),
  }),
  security: z.object({
    sessionMaxHours: z.number(),
    idleTimeoutMinutes: z.number().nullable(),
    minPasswordLength: z.number(),
    invitationDomains: z.array(z.string()),
  }),
} as const;

export type SettingsKey = keyof typeof SECTION_VALUES;
export type SettingsValue<K extends SettingsKey> = z.infer<
  (typeof SECTION_VALUES)[K]
>;
export type BillingDefaults = z.infer<typeof billing>;

/** One section, checked. Generic, so a page gets the fields of its own section. */
export interface SettingsSection<K extends SettingsKey> {
  key: K;
  value: SettingsValue<K>;
  defaults: SettingsValue<K>;
  canEdit: boolean;
}

export function readSection<K extends SettingsKey>(
  key: K,
  raw: Schema<"SettingsSectionState">
): SettingsSection<K> {
  const shape = SECTION_VALUES[key];
  return {
    key,
    value: shape.parse(raw.value) as SettingsValue<K>,
    defaults: shape.parse(raw.defaults) as SettingsValue<K>,
    canEdit: raw.canEdit,
  };
}
