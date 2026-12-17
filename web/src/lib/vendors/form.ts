/** The vendor form: what it holds, accepts and sends. */
import { z } from "zod";

import type { Schema } from "../schema.ts";
import { changedFields, orNull } from "../settings/changes.ts";
import type { Option } from "../settings/options.ts";
import { PAYMENT_TERMS, PURCHASE_CATEGORIES } from "../settings/values.ts";

const optional = (most: number) =>
  z
    .string()
    .trim()
    .max(most, `Use at most ${most} characters.`)
    .transform(orNull);

export const vendorSchema = z.object({
  vendorName: z
    .string()
    .trim()
    .min(1, "Enter the vendor's name.")
    .max(255, "Use at most 255 characters."),
  email: z
    .string()
    .trim()
    .refine((value) => !value || z.email().safeParse(value).success, {
      message: "Enter an email address such as name@example.com.",
    })
    .transform(orNull),
  phonePrimary: optional(50),
  phoneSecondary: optional(50),
  website: optional(500),
  taxIdPin: optional(100),
  vatNumber: optional(100),
  address: optional(5000),
  city: optional(100),
  country: z.string().transform(orNull),
  currency: z.string().min(1, "Choose a currency."),
  category: z.enum(PURCHASE_CATEGORIES),
  paymentTermsDays: z
    .string()
    .transform((days) => (days === "" ? null : Number(days))),
  notes: optional(5000),
});

export type VendorForm = z.input<typeof vendorSchema>;
export type VendorValues = z.output<typeof vendorSchema>;

export const newVendor = (currency: string): VendorForm => ({
  vendorName: "",
  email: "",
  phonePrimary: "",
  phoneSecondary: "",
  website: "",
  taxIdPin: "",
  vatNumber: "",
  address: "",
  city: "",
  country: "KE",
  currency,
  category: "Other",
  paymentTermsDays: "",
  notes: "",
});

export const vendorToForm = (vendor: Schema<"VendorResponse">): VendorForm => ({
  vendorName: vendor.vendor_name,
  email: vendor.email ?? "",
  phonePrimary: vendor.phone_primary ?? "",
  phoneSecondary: vendor.phone_secondary ?? "",
  website: vendor.website ?? "",
  taxIdPin: vendor.tax_id_pin ?? "",
  vatNumber: vendor.vat_number ?? "",
  address: vendor.address ?? "",
  city: vendor.city ?? "",
  country: vendor.country ?? "",
  currency: vendor.currency,
  category: toCategory(vendor.category),
  paymentTermsDays: vendor.payment_terms_days?.toString() ?? "",
  notes: vendor.notes ?? "",
});

/** What changed, as the API takes it. What was cleared is sent as null. */
export function vendorChanges(
  opened: VendorForm,
  values: VendorValues
): Partial<VendorValues> {
  const before = vendorSchema.safeParse(opened).data;
  return before ? changedFields<VendorValues>(before, values) : {};
}

type Category = Schema<"PurchaseCategory">;

/** The API types a saved category as plain text. */
export const toCategory = (category: string): Category =>
  PURCHASE_CATEGORIES.find((known) => known === category) ?? "Other";

export const CATEGORY_OPTIONS: readonly Option<Category>[] =
  PURCHASE_CATEGORIES.map((value) => ({ value, label: value }));

const daysLabel = (days: number) =>
  days === 0 ? "On receipt" : days === 1 ? "1 day" : `${days} days`;

/** Days to pay in: the usual ones, and another number that is in use. */
export function termOptions(current: string): readonly Option[] {
  const days = PAYMENT_TERMS.map((terms) => Number.parseInt(terms, 10) || 0);
  if (current && !days.includes(Number(current))) days.push(Number(current));
  return days
    .sort((a, b) => a - b)
    .map((value) => ({ value: String(value), label: daysLabel(value) }));
}

export const termsText = (days: number | null | undefined): string | null =>
  days === null || days === undefined ? null : daysLabel(days);
