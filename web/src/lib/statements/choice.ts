/**
 * What a statement shows: the period and the currency. It is kept in the
 * page's address, so a link, a reload and Back all give the same statement.
 * The API works out the dates of every period except the custom one.
 */
import type { Schema } from "../schema.ts";

export type StatementRange = Schema<"StatementRange">;

export const RANGES: readonly { value: StatementRange; label: string }[] = [
  { value: "last_12_months", label: "Last 12 months" },
  { value: "this_month", label: "This month" },
  { value: "last_month", label: "Last month" },
  { value: "this_quarter", label: "This quarter" },
  { value: "this_year", label: "This year" },
  { value: "all", label: "Entire account history" },
  { value: "custom", label: "Custom dates" },
];

export interface StatementChoice {
  range: StatementRange;
  /** Only for custom dates, otherwise empty. */
  from: string;
  to: string;
  /** One currency, or empty for every one, each on its own. */
  currency: string;
}

/** What a statement starts with, in the app and in the API. */
export const START: StatementChoice = {
  range: "last_12_months",
  from: "",
  to: "",
  currency: "",
};

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** The choice in an address. What it does not know is left out. */
export function readChoice(
  address: URLSearchParams,
  currencies: readonly string[]
): StatementChoice {
  const day = (name: string) => {
    const value = address.get(name) ?? "";
    return DAY.test(value) ? value : "";
  };
  const range =
    RANGES.find(({ value }) => value === address.get("range"))?.value ??
    START.range;
  const currency = address.get("currency") ?? "";
  return {
    range,
    from: range === "custom" ? day("from") : "",
    to: range === "custom" ? day("to") : "",
    currency: currencies.includes(currency) ? currency : "",
  };
}

/** The address of a choice, without what is the same as at the start. */
export function writeChoice({
  range,
  from,
  to,
  currency,
}: StatementChoice): URLSearchParams {
  const address = new URLSearchParams();
  if (range !== START.range) address.set("range", range);
  if (range === "custom") {
    address.set("from", from);
    address.set("to", to);
  }
  if (currency) address.set("currency", currency);
  return address;
}

/** Why custom dates cannot be used yet, or null when they can. */
export function choiceProblem(
  { range, from, to }: StatementChoice,
  today: string
): string | null {
  if (range !== "custom") return null;
  // A year that is still being typed is a year such as 0020.
  if (from < "1900" || to < "1900") return "Enter the first and the last day.";
  if (from > to) return "The first day must be on or before the last day.";
  return to > today ? "The last day cannot be after today." : null;
}

/** A choice as the API takes it. */
export const choiceQuery = ({ range, from, to, currency }: StatementChoice) => ({
  range,
  period_start: from,
  period_end: to,
  currency,
});
