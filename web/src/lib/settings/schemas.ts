/**
 * What the settings forms accept, with words for what is wrong. The API has
 * the same rules and decides; these only answer sooner.
 */
import { z } from "zod";

import { documentColour } from "../colours.ts";
import { decimal, optionalDecimal, optionalWhole, whole } from "../numbers.ts";
import { orNull, readDomains } from "./changes.ts";
import { PAYMENT_TERMS, PURCHASE_CATEGORIES, TAX_TREATMENTS } from "./values.ts";

/** Optional text; empty is "not set". */
const text = (most: number) =>
  z.string().max(most, `Use at most ${most} characters.`).transform(orNull);

const NAME = /^[^\r\n<>"]*$/;
const NAME_PROBLEM = "Leave out quotes, angle brackets and line breaks.";

/** Optional text printed in email headers and on documents. */
const name = (most: number) =>
  z
    .string()
    .max(most, `Use at most ${most} characters.`)
    .regex(NAME, NAME_PROBLEM)
    .transform(orNull);

const requiredName = (most: number, missing: string) =>
  z
    .string()
    .trim()
    .min(1, missing)
    .max(most, `Use at most ${most} characters.`)
    .regex(NAME, NAME_PROBLEM);

const email = z
  .string()
  .trim()
  .refine((value) => !value || z.email().safeParse(value).success, {
    message: "Enter an email address such as name@example.com.",
  })
  .transform(orNull);

const link = z
  .string()
  .trim()
  .max(300, "Use at most 300 characters.")
  .refine((value) => !value || /^https:\/\/[^\s/$.?#][^\s<>"]*$/i.test(value), {
    message: "Enter a full link that starts with https://",
  })
  .transform(orNull);

export const date = z.string().transform(orNull);

/** Check part of a form that only counts sometimes, with its problems beside its fields. */
export function checkPart<T extends z.ZodType>(
  part: T,
  value: unknown,
  context: z.RefinementCtx,
  ...at: string[]
): z.output<T> | null {
  const result = part.safeParse(value);
  if (result.success) return result.data;
  for (const { path, message: problem } of result.error.issues) {
    context.addIssue({ code: "custom", path: [...at, ...path], message: problem });
  }
  return null;
}

/* Organisation */

export const companySchema = z.object({
  fullName: z
    .string()
    .trim()
    .min(1, "Enter the organisation's name.")
    .max(255, "Use at most 255 characters."),
  locationWatermark: text(255),
  address: text(5000),
  city: text(100),
  email,
  phone: text(30),
  taxPin: z
    .string()
    .trim()
    .toUpperCase()
    .max(50, "Use at most 50 characters.")
    .transform(orNull),
  website: text(255),
});

export const emailSchema = z.object({
  displayName: name(100),
  emailSenderName: name(100),
  supportEmail: email,
  emailFooter: z
    .string()
    .max(500, "Use at most 500 characters.")
    .regex(/^[^<>]*$/, "Leave out angle brackets: this is plain text.")
    .transform(orNull),
  termsUrl: link,
  privacyUrl: link,
});

/* Documents */

export const brandingSchema = z.object({
  documentHeader: documentColour,
  documentAccent: documentColour,
  documentName: name(60),
  tagline: name(120),
});

const prefix = z
  .string()
  .trim()
  .toUpperCase()
  .regex(/^[A-Z][A-Z0-9]{0,7}$/, "Use 1 to 8 letters or digits, starting with a letter.");
const days = whole({ min: 0, max: 365 });
const terms = text(2000);
const message = text(5000);

export const documentsSchema = z.object({
  invoiceDueDays: days,
  quoteValidDays: days,
  expenseDueDays: days,
  invoicePrefix: prefix,
  quotePrefix: prefix,
  expensePrefix: prefix,
  purchaseOrderPrefix: prefix,
  invoiceTerms: terms,
  quoteTerms: terms,
  purchaseOrderTerms: terms,
  invoiceMessage: message,
  quoteMessage: message,
  purchaseOrderMessage: message,
  jurisdiction: z.string(),
});

/* Money */

export const billing = z.object({
  paymentTerms: z.enum(PAYMENT_TERMS),
  taxTreatment: z.enum(TAX_TREATMENTS),
  creditLimit: decimal({ places: 2 }),
});

export const rate = { places: 6, digits: 8, positive: true };

export const moneySchema = z.object({
  kesPerUsd: decimal(rate),
  ratesAsOf: date,
  reportingCurrency: z.string(),
  usdBilling: billing,
  kesBilling: billing,
});

const account = z
  .string()
  .trim()
  .min(1, "Enter the account number.")
  .regex(
    /^[A-Za-z0-9][A-Za-z0-9 -]{0,33}$|^$/,
    "Use letters, digits, spaces and hyphens, at most 34."
  );

const bank = z.object({
  accountName: requiredName(100, "Enter the name on the account."),
  accountNumber: account,
  currency: z.string(),
  bankName: requiredName(100, "Enter the bank."),
  branch: name(100),
  swiftCode: z
    .string()
    .trim()
    .toUpperCase()
    .regex(/^([A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?)?$/, "A SWIFT code is 8 or 11 letters and digits.")
    .transform(orNull),
});

const mpesa = z.object({
  paybill: z.string().trim().regex(/^\d{5,7}$/, "A paybill number is 5 to 7 digits."),
  account,
  name: name(100),
});

/** A part that is switched off is not checked and is saved as "not set". */
const when = <T extends z.ZodType>(part: T) =>
  z
    .custom<z.input<T> & { on: boolean }>()
    .transform((value, context) =>
      value.on ? checkPart(part, value, context) : null
    );

export const paymentsSchema = z.object({ bank: when(bank), mpesa: when(mpesa) });

const amountPerCurrency = z.record(z.string(), optionalDecimal({ places: 2, digits: 12 }));

export const reportsSchema = z.object({
  costOfSalesCategories: z.array(z.enum(PURCHASE_CATEGORIES)),
  startingCash: z.record(
    z.string(),
    optionalDecimal({ places: 2, min: Number.NEGATIVE_INFINITY })
  ),
});

/* Sales Desk */

export const salesDeskSchema = z.object({
  stageProbabilities: z.record(z.string(), decimal({ places: 2, max: 100 })),
  highValue: z.record(
    z.string(),
    optionalDecimal({ places: 2, digits: 12, positive: true })
  ),
  defaultRepQuota: amountPerCurrency,
  repQuotas: z.record(z.string(), amountPerCurrency),
  annualBillingDiscountPct: decimal({ places: 2, max: 99.99 }),
  onboardingTasks: z
    .array(
      z.object({
        label: z
          .string()
          .trim()
          .min(1, "Enter the task, or remove it.")
          .max(255, "Use at most 255 characters."),
      })
    )
    .min(1, "Keep at least one task.")
    .max(20, "Use at most 20 tasks."),
});

export type SalesDeskInput = z.input<typeof salesDeskSchema>;

/* People */

export const securitySchema = (longestSession: number) =>
  z.object({
    sessionMaxHours: whole({ min: 1, max: longestSession }),
    idleTimeoutMinutes: optionalWhole({ min: 30, max: 10_080 }),
    minPasswordLength: whole({ min: 8, max: 64 }),
    invitationDomains: z
      .string()
      .transform(readDomains)
      .refine((domains) => domains.length <= 20, "List at most 20 domains.")
      .refine((domains) => domains.every((domain) => DOMAIN.test(domain)), {
        message: "Enter domains such as example.com, one per line.",
      }),
  });

const DOMAIN =
  /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$/;

export const inviteSchema = z.object({
  email: z.string().trim().pipe(z.email("Enter an email address such as name@example.com.")),
  firstName: z.string().trim().min(1, "Enter a first name.").max(100, "Use at most 100 characters."),
  lastName: z.string().trim().min(1, "Enter a last name.").max(100, "Use at most 100 characters."),
  role: z.enum(["admin", "manager", "member"]),
});

export const profileSchema = inviteSchema.pick({ firstName: true, lastName: true });
