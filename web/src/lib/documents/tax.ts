/** The tax a line of a quote, invoice or order can have. */
import type { Schema } from "../schema.ts";
import { withCurrent, type Option } from "../settings/options.ts";

export type TaxType = Schema<"TaxType">;

const LABELS: Record<TaxType, string> = {
  vat_16: "VAT 16%",
  vat_0: "Zero-rated (0%)",
  exempt: "Exempt",
  no_tax: "No tax",
  petroleum_vat_8: "Petroleum VAT 8%",
  petroleum_vat_13: "Petroleum VAT 13%",
  // Only on older documents.
  vat_8: "VAT 8% (old rate)",
};

const ALWAYS: readonly TaxType[] = ["vat_16", "vat_0", "exempt", "no_tax"];

/** The reduced rates on fuel, and the dates the law gives them. */
const PETROLEUM: readonly { tax: TaxType; from: string; to: string }[] = [
  { tax: "petroleum_vat_8", from: "2018-09-01", to: "2023-06-30" },
  { tax: "petroleum_vat_13", from: "2026-04-15", to: "2026-04-15" },
  { tax: "petroleum_vat_8", from: "2026-04-16", to: "2026-10-14" },
];

export const taxLabel = (tax: string): string => LABELS[tax as TaxType] ?? tax;

/** What can be chosen on a date, and the tax the line has already. */
export function taxOptions(date: string, current?: string): readonly Option[] {
  const petroleum = PETROLEUM.filter(
    ({ from, to }) => from <= date && date <= to
  );
  const options = [...ALWAYS, ...petroleum.map(({ tax }) => tax)].map(
    (value) => ({ value, label: LABELS[value] })
  );
  return withCurrent(options, current ?? null).map(({ value }) => ({
    value,
    label: taxLabel(value),
  }));
}

const BY_TREATMENT: Record<Schema<"TaxTreatment">, TaxType> = {
  "VAT 16%": "vat_16",
  "Zero-rated (export)": "vat_0",
  Exempt: "exempt",
};

/**
 * The tax a new line starts with: the customer's own treatment, and without
 * one VAT in shillings and zero-rated in any other currency.
 */
export function startingTax(currency: string, treatment?: string): TaxType {
  return (
    BY_TREATMENT[treatment as Schema<"TaxTreatment">] ??
    (currency === "KES" ? "vat_16" : "vat_0")
  );
}
