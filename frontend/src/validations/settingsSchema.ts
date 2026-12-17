/**
 * Settings form schemas (Organisation + Documents tabs).
 *
 * Converges the Settings pages on the react-hook-form + zod pattern already
 * used by AddCustomerModal / CustomerDetailsForm .
 *
 * The rules mirror `OwnerProfileUpdate` in `api/app/modules/owner/schemas.py`
 * and deliberately go no further: the backend normalises rather than rejects
 * most of these fields, so adding a stricter client-side gate would block
 * saves that the API accepts today. Two cases worth calling out:
 *
 *  - `website` is length-checked only. The API's `_normalise_website` accepts
 *    a bare "example.com" and prefixes "https://", so `z.url()` — used in
 *    customerSchema, where the contract differs — would reject a value the
 *    server stores happily.
 *  - `phone` is length-checked only, for the same reason plus one of our own:
 *    this form seeds straight from `profile.phone` without stripping a
 *    country prefix, so a stored "+254700000000" must remain valid on a field
 *    the user never touched.
 */

import { z } from "zod";

// Mirror the backend caps (api/app/constants/settings_defaults.py).
export const MAX_DEFAULT_TERMS_LENGTH = 2000;
export const MAX_DEFAULT_SEND_MESSAGE_LENGTH = 5000;

export const organisationSchema = z.object({
  // full_name: str = Field(..., min_length=1, max_length=255) with a
  // blank-to-none before-validator, so whitespace alone is rejected too.
  fullName: z
    .string()
    .trim()
    .min(1, "Business name is required.")
    .max(255, "Business name must be at most 255 characters"),
  locationWatermark: z
    .string()
    .max(255, "Location must be at most 255 characters")
    .optional(),
  address: z
    .string()
    .max(5000, "Address must be at most 5000 characters")
    .optional(),
  // Optional: documents print "City, Country" when set and the country alone
  // when not, so leaving it blank costs nothing.
  city: z
    .string()
    .max(100, "City must be at most 100 characters")
    .optional(),
  email: z
    .email("Please enter a valid email address")
    .max(255, "Email must be at most 255 characters")
    .optional()
    .or(z.literal("")),
  phone: z
    .string()
    .max(30, "Phone number must be at most 30 characters")
    .optional(),
  taxPin: z
    .string()
    .max(50, "Tax ID/PIN must be at most 50 characters")
    .optional(),
  website: z
    .string()
    .max(255, "Website must be at most 255 characters")
    .optional(),
});

export type OrganisationFormData = z.infer<typeof organisationSchema>;


// Branding, Colours, Locale and formats, Members and My preferences.
// Rules mirror api/app/modules/settings/sections.py, preferences.py and
// api/app/modules/members/schemas.py; the API stays authoritative (its 422s
// are shown under the same fields).

const HEX_COLOUR = /^#[0-9a-fA-F]{6}$/;
const LOCALE = /^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$/;
const NAME_CHARS = /^[^\r\n<>"]*$/;

/** WCAG contrast of a hex colour against white (mirrors the API check). */
export function contrastWithWhite(hex: string): number {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const luminance = 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
  return 1.05 / (luminance + 0.05);
}

const hexColour = z.string().trim().regex(HEX_COLOUR, "Use a six-digit hex colour such as #912b90");

const textBearingColour = hexColour.refine(
  (value) => !HEX_COLOUR.test(value) || contrastWithWhite(value) >= 4.5,
  "This colour is too light to carry white text; choose a darker shade"
);

const optionalName = z
  .string()
  .max(100, "Must be at most 100 characters")
  .regex(NAME_CHARS, "Names cannot contain line breaks, quotes or angle brackets");

const HTTPS_URL = /^https:\/\/[^\s/$.?#].[^\s]*$/i;

const optionalLink = z
  .string()
  .trim()
  .max(300, "Links can be at most 300 characters")
  .refine((value) => value === "" || HTTPS_URL.test(value), "Use an https:// address");

export const brandingSchema = z.object({
  displayName: optionalName,
  emailSenderName: optionalName,
  emailFooter: z.string().max(500, "The footer can be at most 500 characters"),
  supportEmail: z
    .string()
    .trim()
    .max(255)
    .refine((value) => value === "" || z.email().safeParse(value).success, "Enter a valid email address"),
  termsUrl: optionalLink,
  privacyUrl: optionalLink,
});

export type BrandingFormData = z.infer<typeof brandingSchema>;

export const coloursSchema = z.object({
  primary: textBearingColour,
  secondary: textBearingColour,
  accent: hexColour,
  // Empty means "same as the primary / secondary colour".
  documentHeader: z.union([z.literal(""), textBearingColour]),
  documentAccent: z.union([z.literal(""), textBearingColour]),
});

export type ColoursFormData = z.infer<typeof coloursSchema>;

export const localeSchema = z.object({
  locale: z.string().trim().regex(LOCALE, "Use a locale such as en-KE or en-GB"),
  timeZone: z.string().trim().min(1, "Choose a time zone"),
  dateStyle: z.enum(["default", "day_month_year", "month_day_year", "numeric", "iso"]),
  currencyDisplay: z.enum(["default", "symbol", "code"]),
  allowLocaleOverride: z.boolean(),
  allowTimeZoneOverride: z.boolean(),
  clock: z.enum(["locale", "12h", "24h"]),
  firstDayOfWeek: z.enum(["monday", "sunday", "saturday"]),
  fiscalYearStartMonth: z.number().int().min(1).max(12),
});

export type LocaleFormData = z.infer<typeof localeSchema>;

// Money and tax, Documents and Sales Desk. Decimals are typed as text and
// sent as strings, as the API stores them.

const decimalText = (label: string, places: number) =>
  z
    .string()
    .trim()
    .regex(
      new RegExp(`^\\d+(\\.\\d{1,${places}})?$`),
      `${label} must be a number with up to ${places} decimal places`
    );

const positiveRate = (label: string) =>
  decimalText(label, 6).refine((value) => Number(value) > 0, `${label} must be more than 0`);

const billingDefaultsSchema = z.object({
  paymentTerms: z.enum(["On receipt", "14 days", "30 days", "45 days", "60 days"]),
  taxTreatment: z.enum(["VAT 16%", "Zero-rated (export)", "Exempt"]),
  creditLimit: decimalText("Credit limit", 2),
});

export const moneySchema = z.object({
  kesPerUsd: positiveRate("The KES rate"),
  ratesAsOf: z.string(),
  usdBilling: billingDefaultsSchema,
  kesBilling: billingDefaultsSchema,
  reportingCurrency: z.enum(["KES", "USD"]),
});

export type MoneyFormData = z.infer<typeof moneySchema>;

const days = (label: string) =>
  z
    .number({ error: `${label} must be a whole number of days` })
    .int(`${label} must be a whole number of days`)
    .min(0, `${label} cannot be negative`)
    .max(365, `${label} can be at most 365 days`);

const prefix = z
  .string()
  .trim()
  .toUpperCase()
  .regex(/^[A-Z][A-Z0-9]{0,7}$/, "Use 1 to 8 capital letters or digits, starting with a letter");

const terms = z
  .string()
  .max(MAX_DEFAULT_TERMS_LENGTH, `Terms can be at most ${MAX_DEFAULT_TERMS_LENGTH} characters`);

const message = z
  .string()
  .max(
    MAX_DEFAULT_SEND_MESSAGE_LENGTH,
    `Email text can be at most ${MAX_DEFAULT_SEND_MESSAGE_LENGTH} characters`
  );

export const documentsSchema = z.object({
  invoiceDueDays: days("Invoice terms"),
  quoteValidDays: days("Quote validity"),
  expenseDueDays: days("Expense terms"),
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
  jurisdiction: z.string().length(2, "Choose a country"),
});

export type DocumentsFormData = z.infer<typeof documentsSchema>;

const DOMAIN = /^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;

export const securitySchema = z.object({
  sessionMaxHours: z
    .number({ error: "Enter a number of hours" })
    .int("Enter a whole number of hours")
    .min(1, "At least 1 hour"),
  // Empty turns idle sign-out off.
  idleTimeoutMinutes: z.union([
    z.literal(""),
    z
      .string()
      .regex(/^\d+$/, "Enter a whole number of minutes")
      .refine((value) => Number(value) >= 30 && Number(value) <= 10080, "Between 30 minutes and 7 days"),
  ]),
  minPasswordLength: z
    .number({ error: "Enter a number of characters" })
    .int()
    .min(8, "At least 8 characters")
    .max(64, "At most 64 characters"),
  // One domain per line.
  invitationDomains: z
    .string()
    .refine(
      (value) =>
        value
          .split(/[\s,]+/)
          .map((d) => d.trim().toLowerCase().replace(/^@/, ""))
          .filter(Boolean)
          .every((d) => DOMAIN.test(d)),
      "List domains such as example.com, one per line"
    ),
});

export type SecurityFormData = z.infer<typeof securitySchema>;

const percent = z
  .string()
  .trim()
  .regex(/^\d+(\.\d{1,2})?$/, "Use a percentage such as 25")
  .refine((value) => Number(value) <= 100, "At most 100%");

const quotas = z.record(
  z.string(),
  z
    .string()
    .trim()
    .regex(/^(\d+(\.\d{1,2})?)?$/, "Use an amount such as 360000")
);

export const pipelineSchema = z.object({
  // Keyed by the API's stage values; shown and typed as percentages.
  probabilities: z.object({
    activation: percent,
    qualification: percent,
    proposal_quote: percent,
    negotiation: percent,
  }),
  // Currency -> quota; empty means none.
  defaultQuota: quotas,
  // Rep id -> currency -> quota; empty means the default.
  quotas: z.record(z.string(), quotas),
});

export type PipelineFormData = z.infer<typeof pipelineSchema>;

export const onboardingTemplateSchema = z.object({
  tasks: z
    .array(
      z.object({
        label: z.string().trim().min(1, "Enter the task").max(255, "At most 255 characters"),
      })
    )
    .min(1, "Keep at least one task")
    .max(20, "At most 20 tasks"),
});

export type OnboardingTemplateFormData = z.infer<typeof onboardingTemplateSchema>;

export const preferencesSchema = z.object({
  locale: z.string().trim().regex(LOCALE, "Use a locale such as en-KE or en-GB").or(z.literal("")),
  timeZone: z.string(),
  textSize: z.number().int().min(100).max(150),
  reducedMotion: z.boolean(),
  density: z.enum(["comfortable", "compact"]),
  rowsPerPage: z.union([z.literal(10), z.literal(20), z.literal(50), z.literal(100)]),
  landingPage: z.string().min(1),
  // "" = ask at sign-in.
  defaultOrganisationId: z.string(),
  clock: z.enum(["organisation", "12h", "24h"]),
  sidebarCollapsed: z.boolean(),
  notifyDealAssigned: z.boolean(),
  notifyInvoiceOverdue: z.boolean(),
});

export const profileSchema = z.object({
  firstName: z.string().trim().min(1, "First name is required").max(100),
  lastName: z.string().trim().min(1, "Last name is required").max(100),
});

export type ProfileFormData = z.infer<typeof profileSchema>;

export type PreferencesFormData = z.infer<typeof preferencesSchema>;

export const inviteSchema = z.object({
  email: z.email("Please enter a valid email address").max(255),
  firstName: z.string().trim().min(1, "First name is required").max(100),
  lastName: z.string().trim().min(1, "Last name is required").max(100),
  role: z.enum(["admin", "manager", "member"]),
});

export type InviteFormData = z.infer<typeof inviteSchema>;