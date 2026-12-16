/** The customer form: what it holds, accepts and sends. */
import { z } from "zod";

import { camelPath } from "../forms.ts";
import { optionalDecimal } from "../numbers.ts";
import type { Schema } from "../schema.ts";
import { changedFields, orNull } from "../settings/changes.ts";

export const INDUSTRIES = [
  "Financial services",
  "Healthcare",
  "Education",
  "Logistics & transport",
  "Hospitality & tourism",
  "Agriculture & export",
  "Insurance",
  "Manufacturing",
  "Professional services",
  "NGO / Non-profit",
  "Retail",
  "Other",
] as const satisfies readonly Schema<"Industry">[];

const optional = (least: number, most: number) =>
  z
    .string()
    .trim()
    .refine((value) => !value || value.length >= least, {
      message: `Use at least ${least} characters.`,
    })
    .refine((value) => value.length <= most, {
      message: `Use at most ${most} characters.`,
    })
    .transform(orNull);

export const customerSchema = z
  .object({
    customerType: z.enum(["business", "individual"]),
    companyName: optional(1, 255),
    firstName: optional(1, 100),
    lastName: optional(1, 100),
    email: z
      .string()
      .trim()
      .refine((value) => !value || z.email().safeParse(value).success, {
        message: "Enter an email address such as name@example.com.",
      })
      .transform(orNull),
    phone: optional(5, 30),
    website: optional(3, 500),
    vatNumber: optional(1, 50),
    industry: z.string().transform(orNull),
    address: optional(5, 500),
    address2: optional(1, 500),
    city: optional(2, 100),
    postalCode: optional(3, 20),
    country: z.string().transform(orNull),
    currency: z.string().min(1, "Choose a currency."),
    // Only for a new customer: later they are part of a billing profile.
    paymentTermsDays: z
      .string()
      .transform((days) => (days === "" ? null : Number(days))),
    creditLimit: optionalDecimal({ places: 2 }),
  })
  .superRefine((form, context) => {
    const need = (field: string, value: string | null, message: string) => {
      if (!value) context.addIssue({ code: "custom", path: [field], message });
    };
    if (form.customerType === "business") {
      need("companyName", form.companyName, "Enter the company name.");
    } else {
      need("firstName", form.firstName, "Enter the first name.");
      need("lastName", form.lastName, "Enter the last name.");
      need("phone", form.phone, "Enter a phone number. A person needs one.");
    }
  });

export type CustomerForm = z.input<typeof customerSchema>;
export type CustomerValues = z.output<typeof customerSchema>;

export const newCustomer = (currency: string): CustomerForm => ({
  customerType: "business",
  companyName: "",
  firstName: "",
  lastName: "",
  email: "",
  phone: "",
  website: "",
  vatNumber: "",
  industry: "",
  address: "",
  address2: "",
  city: "",
  postalCode: "",
  country: "KE",
  currency,
  paymentTermsDays: "",
  creditLimit: "",
});

export const customerToForm = (
  customer: Schema<"CustomerResponse">
): CustomerForm => ({
  customerType:
    customer.customer_type === "individual" ? "individual" : "business",
  companyName: customer.company_name ?? "",
  firstName: customer.first_name ?? "",
  lastName: customer.last_name ?? "",
  email: customer.email ?? "",
  phone: customer.phone ?? "",
  website: customer.website ?? "",
  vatNumber: customer.vat_number ?? "",
  industry: customer.industry ?? "",
  address: customer.address ?? "",
  address2: customer.address2 ?? "",
  city: customer.city ?? "",
  postalCode: customer.postal_code ?? "",
  country: customer.country ?? "",
  currency: customer.currency,
  paymentTermsDays: "",
  creditLimit: "",
});

/** What a new customer is created with. Empty terms are those in Settings. */
export const toNewCustomer = ({ industry, ...values }: CustomerValues) =>
  ({
    ...values,
    industry: industry as Schema<"Industry"> | null,
  }) satisfies Schema<"CustomerCreate">;

/** What changed, as the API takes it. What was cleared is sent as null. */
export function customerChanges(
  opened: CustomerForm,
  values: CustomerValues
): Partial<CustomerValues> {
  const before = customerSchema.safeParse(opened).data;
  return before ? changedFields<CustomerValues>(before, values) : {};
}

/** The API calls the name of a customer just "name". */
export const customerField =
  (type: CustomerForm["customerType"]) =>
  (path: string): string =>
    path === "name"
      ? type === "business"
        ? "companyName"
        : "firstName"
      : camelPath(path);

/** "14 days" is 14, "On receipt" is 0. */
export const termDays = (terms: string): number =>
  Number.parseInt(terms, 10) || 0;
