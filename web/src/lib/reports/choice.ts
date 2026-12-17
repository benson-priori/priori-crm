/**
 * What a report shows: the period, what it is compared with, and the
 * currency. It is kept in the page's address, in the API's own words, so a
 * link, a reload and Back all give the same report. The API works out the
 * dates of every period except the custom one.
 */
import { dayIn, daysProblem } from "../days.ts";
import { daysBetween } from "../formats.ts";
import type { Query } from "../query.ts";
import type { Schema } from "../schema.ts";

export type ReportRange = Schema<"RangePreset">;
export type Comparison = Schema<"Comparison">;

export const RANGES: readonly { value: ReportRange; label: string }[] = [
  { value: "this_month", label: "This month" },
  { value: "last_month", label: "Last month" },
  { value: "this_quarter", label: "This quarter" },
  { value: "last_quarter", label: "Last quarter" },
  { value: "this_year", label: "This year" },
  { value: "last_year", label: "Last year" },
  { value: "last_12_months", label: "Last 12 months" },
  { value: "custom", label: "Custom dates" },
];

export const COMPARISONS: readonly { value: Comparison; label: string }[] = [
  { value: "previous", label: "Previous period" },
  { value: "last_year", label: "Same period last year" },
  { value: "none", label: "No comparison" },
];

export interface ReportChoice {
  range: ReportRange;
  /** Only for custom dates, otherwise empty. */
  dateFrom: string;
  dateTo: string;
  compare: Comparison;
  /** Always one: amounts in different currencies are never added up. */
  currency: string;
}

/** The names a choice has in an address. */
const NAMES = ["range", "dateFrom", "dateTo", "compare", "currency"] as const;

/** The most days the API takes: about five years. */
const LONGEST = 1830;

const one = <V extends string>(
  options: readonly { value: V }[],
  value: string | null,
  otherwise: V
): V => options.find((option) => option.value === value)?.value ?? otherwise;

/** What a report starts with, in the app and in the API. */
export const startChoice = (currency: string): ReportChoice => ({
  range: "this_year",
  dateFrom: "",
  dateTo: "",
  compare: "previous",
  currency,
});

/** The choice in an address. What it does not know is left out. */
export function readReportChoice(
  address: URLSearchParams,
  currencies: readonly string[],
  reportingCurrency: string
): ReportChoice {
  const start = startChoice(reportingCurrency);
  const range = one(RANGES, address.get("range"), start.range);
  const currency = address.get("currency") ?? "";
  return {
    range,
    dateFrom: range === "custom" ? dayIn(address, "dateFrom") : "",
    dateTo: range === "custom" ? dayIn(address, "dateTo") : "",
    compare: one(COMPARISONS, address.get("compare"), start.compare),
    currency: currencies.includes(currency) ? currency : start.currency,
  };
}

/**
 * An address with a choice in it. What is the same as at the start is left
 * out, and so is the page, which was of other rows.
 */
export function writeReportChoice(
  address: URLSearchParams,
  choice: ReportChoice,
  reportingCurrency: string
): URLSearchParams {
  const next = new URLSearchParams(address);
  const start = startChoice(reportingCurrency);
  next.delete("page");
  for (const name of NAMES) {
    // Dates that are still empty stay, so the fields do not jump back.
    const custom = choice.range === "custom" && name.startsWith("date");
    if (choice[name] !== start[name] || custom) next.set(name, choice[name]);
    else next.delete(name);
  }
  return next;
}

/** Why the dates cannot be used yet, or null when they can. */
export function reportProblem(
  { range, dateFrom, dateTo }: ReportChoice,
  today: string
): string | null {
  if (range !== "custom") return null;
  const problem = daysProblem(dateFrom, dateTo, today);
  if (problem) return problem;
  return daysBetween(dateFrom, dateTo) >= LONGEST
    ? "Choose five years or less."
    : null;
}

/** The query of the same report somewhere else, such as its ledger. */
export const reportQuery = (choice: ReportChoice): Query => ({ ...choice });
