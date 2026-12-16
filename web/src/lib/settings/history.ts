/** The settings history in words. The API keeps field names and raw values. */

// Both spellings are in older entries: the API's names and the database's.
const LABELS: Record<string, string> = {
  fullName: "Business name",
  locationWatermark: "Location",
  taxPin: "KRA PIN",
  vatEnabled: "VAT registered",
  vatRate: "VAT rate",
  defaultTermsAndConditions: "Default terms",
  defaultSendMessage: "Default message",
  onboardingTaskTemplate: "Onboarding tasks",
  dealStageProbabilities: "Stage chances",
  stageProbabilities: "Stage chances",
  repQuarterlyTargets: "Quotas",
  repQuotas: "Quotas per person",
  defaultRepQuota: "Default yearly quota",
  documentHeader: "Primary colour on documents",
  documentAccent: "Accent colour on documents",
  documentName: "Name on documents",
  kesPerUsd: "KES per US dollar",
  kesRate: "KES for one",
  ratesAsOf: "Rates checked on",
  usdBilling: "New customers in USD",
  kesBilling: "New customers in KES",
  mpesa: "M-Pesa",
  invoiceDueDays: "Invoice due (days)",
  quoteValidDays: "Quote valid (days)",
  expenseDueDays: "Expense due (days)",
  annualBillingDiscountPct: "Annual discount (%)",
  termsUrl: "Terms link",
  privacyUrl: "Privacy link",
};

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** People's names by id, for the settings that are kept per person. */
export type Names = Readonly<Record<string, string>>;

export function fieldLabel(field: string, names: Names = {}): string {
  if (UUID.test(field)) return names[field] ?? "Someone who left";
  // A currency.
  if (/^[A-Z]{3}$/.test(field)) return field;
  const name = field.replace(/_([a-z])/g, (_, letter: string) =>
    letter.toUpperCase()
  );
  const known = Object.hasOwn(LABELS, name) ? LABELS[name] : undefined;
  if (known) return known;
  const spaced = name.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function describeValue(value: unknown, names: Names = {}): string {
  if (value === null || value === undefined || value === "") return "Not set";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    return value.length ? value.map((inner) => describeValue(inner, names)).join("; ") : "None";
  }
  if (typeof value === "object") {
    const parts = Object.entries(value)
      .filter(([, inner]) => inner !== null && inner !== "")
      .map(([field, inner]) => {
        const text = describeValue(inner, names);
        // Amounts of one person among others.
        return `${fieldLabel(field, names)}: ${UUID.test(field) ? `(${text})` : text}`;
      });
    return parts.length ? parts.join(", ") : "None";
  }
  return String(value);
}

/** Counters the API keeps for itself. */
const HIDDEN = ["onboardingTemplateVersion", "onboarding_template_version"];

export interface Change {
  field: string;
  label: string;
  before: string;
  after: string;
}

export function listChanges(
  before: Record<string, unknown> | null | undefined,
  after: Record<string, unknown> | null | undefined,
  names: Names = {}
): Change[] {
  const fields = new Set([
    ...Object.keys(before ?? {}),
    ...Object.keys(after ?? {}),
  ]);
  for (const field of HIDDEN) fields.delete(field);
  return [...fields].map((field) => ({
    field,
    label: fieldLabel(field),
    before: describeValue(before?.[field], names),
    after: describeValue(after?.[field], names),
  }));
}
