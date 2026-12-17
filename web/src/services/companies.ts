/** The companies of the Sales Desk, apart from the customers of accounting. */
import type { Choice } from "@/components/ui/Combobox";
import { apiGet, apiSend, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";

export type Company = Schema<"CompanyResponse">;
export type CompanyDetail = Schema<"CompanyDetailResponse">;
export type CompanyCounts = Schema<"CompanyCounts">;
/** Something that happened on one of a company's deals. */
export type CompanyActivity = Schema<"RecentUpdate">;

const COMPANIES = "sales-desk/companies";

export const getCompany = (id: string, signal?: AbortSignal) =>
  apiGet<CompanyDetail>(`${COMPANIES}/${id}`, undefined, signal);

export const getCompanyCounts = (query: Query, signal?: AbortSignal) =>
  apiGet<CompanyCounts>(`${COMPANIES}/counts`, query, signal);

/** The company a customer is on the Sales Desk, if it is one. */
export const getCompanyOfCustomer = async (
  customerId: string,
  signal?: AbortSignal
): Promise<Company | null> =>
  (
    await apiGet<{ items: Company[] }>(
      COMPANIES,
      { customerId, per_page: 1 },
      signal
    )
  ).items[0] ?? null;

export interface CompanyChoice extends Choice {
  company: Company;
}

export const companyChoice = (company: Company): CompanyChoice => ({
  id: company.id,
  label: company.name,
  detail: [company.contact, company.currency].filter(Boolean).join(" · "),
  company,
});

export const searchCompanies = async (
  search: string,
  signal: AbortSignal
): Promise<CompanyChoice[]> =>
  (
    await apiGet<{ items: Company[] }>(
      COMPANIES,
      { search, per_page: 20 },
      signal
    )
  ).items.map(companyChoice);

export const createCompany = (company: Schema<"CompanyCreate">) =>
  apiSend<Company>("POST", COMPANIES, company);

export const updateCompany = (
  { id, version }: Pick<Company, "id" | "version">,
  changes: Schema<"CompanyUpdate">
) =>
  apiSend<Company>("PUT", `${COMPANIES}/${id}`, changes, {
    expectedVersion: version,
  });

/** Say which customer a company is. Null: none. */
export const linkCustomer = (id: string, customerId: string | null) =>
  apiSend<Company>("PUT", `${COMPANIES}/${id}/customer`, {
    customerId,
  } satisfies Schema<"CompanyCustomerLink">);
