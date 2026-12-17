/** The form of a Sales Desk company. */
import { z } from "zod";

import type { Schema } from "../schema.ts";
import { orNull } from "../settings/changes.ts";
import { optionalEmail, optionalText, requiredText } from "../texts.ts";

export const companySchema = z.object({
  name: requiredText(255, "Enter the company name."),
  industry: optionalText({ most: 100 }),
  contact: optionalText({ most: 255 }),
  email: optionalEmail,
  phone: optionalText({ least: 5, most: 30 }),
  city: optionalText({ least: 2, most: 100 }),
  tenantDomain: optionalText({ most: 255 }),
  currency: z.string().min(1, "Choose a currency."),
  ownerId: z.string().transform(orNull),
});

export type CompanyForm = z.input<typeof companySchema>;

export const newCompany = (currency: string, ownerId: string): CompanyForm => ({
  name: "",
  industry: "",
  contact: "",
  email: "",
  phone: "",
  city: "",
  tenantDomain: "",
  currency,
  ownerId,
});

export const companyToForm = (
  company: Schema<"CompanyResponse">
): CompanyForm => ({
  name: company.name,
  industry: company.industry ?? "",
  contact: company.contact ?? "",
  email: company.email ?? "",
  phone: company.phone ?? "",
  city: company.city ?? "",
  tenantDomain: company.tenant_domain ?? "",
  currency: company.currency,
  ownerId: company.owner?.id ?? "",
});
