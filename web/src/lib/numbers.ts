/**
 * Amounts, rates and counts as people type them. Decimals stay text all the
 * way to the API, so nothing is rounded on the way.
 */
import { z } from "zod";

const PLAIN = /^-?\d+(\.\d+)?$/;
const GROUPED = /^-?\d{1,3}(,\d{3})+(\.\d+)?$/;

/** "1,250.50" is "1250.50"; null for anything that is not clearly a number. */
export function parseDecimal(text: string): string | null {
  const value = text.replace(/\s/g, "");
  if (PLAIN.test(value)) return value;
  // A comma only where thousands go: "12,5" could mean two things.
  return GROUPED.test(value) ? value.replaceAll(",", "") : null;
}

/** "130.500000" is "130.5": the API pads rates to their full length. */
export function plainDecimal(value: string): string {
  return value.includes(".") ? value.replace(/\.?0+$/, "") : value;
}

interface DecimalRules {
  /** Most digits after the point. */
  places: number;
  /** Most digits before the point. */
  digits?: number;
  min?: number;
  max?: number;
  /** Zero is not allowed either. */
  positive?: boolean;
}

function problem(value: string, rules: DecimalRules): string | null {
  const { places, digits = 13, min = 0, max, positive = false } = rules;
  const [whole = "", decimals = ""] = value.replace("-", "").split(".");
  if (decimals.length > places) {
    return places === 0
      ? "Enter a whole number."
      : `Use at most ${places} decimal places.`;
  }
  if (whole.replace(/^0+/, "").length > digits) return "This is too large.";
  const number = Number(value);
  if (positive && number <= 0) return "Enter a number above zero.";
  if (number < min) return min === 0 ? "This cannot be negative." : `Enter ${min} or more.`;
  if (max !== undefined && number > max) return `Enter ${max} or less.`;
  return null;
}

/** An optional decimal in a form: text in, the API's text or null out. */
export const optionalDecimal = (rules: DecimalRules) =>
  z.string().transform((text, context): string | null => {
    if (!text.trim()) return null;
    const value = parseDecimal(text);
    const message =
      value === null ? "Enter a number such as 1250.50." : problem(value, rules);
    if (message) context.addIssue({ code: "custom", message });
    return value;
  });

const REQUIRED = "Enter a number.";

export const decimal = (rules: DecimalRules) =>
  optionalDecimal(rules).transform((value, context) => {
    if (value === null) context.addIssue({ code: "custom", message: REQUIRED });
    return value ?? "";
  });

const counted = (rules: { min: number; max?: number }) => ({
  places: 0,
  ...rules,
});

/** An optional whole number: text in, a number or null out. */
export const optionalWhole = (rules: { min: number; max?: number }) =>
  optionalDecimal(counted(rules)).transform((value) =>
    value === null ? null : Number(value)
  );

export const whole = (rules: { min: number; max?: number }) =>
  decimal(counted(rules)).transform(Number);
