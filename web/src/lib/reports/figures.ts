/** How a figure changed, and how it is written in a chart. */
import { isNegative, isZero } from "../numbers.ts";

export interface ChangeText {
  /** "12%", "New", or "0%" when nothing changed. */
  text: string;
  direction: "up" | "down" | "none";
}

/**
 * The change from the comparison period. Nothing without one, or when there
 * was nothing then and now. `percent` is the API's.
 */
export function changeText(
  amount: string | number,
  previous: string | number | null | undefined,
  percent: number | null | undefined
): ChangeText | null {
  if (previous === null || previous === undefined) return null;
  const now = String(amount);
  if (isZero(String(previous))) {
    if (isZero(now)) return null;
    return { text: "New", direction: isNegative(now) ? "down" : "up" };
  }
  if (!percent) return { text: "0%", direction: "none" };
  const size = Math.round(Math.abs(percent) * 10) / 10;
  return { text: `${size}%`, direction: percent > 0 ? "up" : "down" };
}

/** A share in percent, to one decimal; null when there is no whole. */
export function shareOf(part: string, whole: string): number | null {
  return isZero(whole)
    ? null
    : Math.round((Number(part) / Number(whole)) * 1000) / 10;
}

const STEPS = [1, 2, 2.5, 5, 10];

/** The round numbers of an axis, from the top one down to nothing. */
export function axisTicks(highest: number): number[] {
  if (highest <= 0) return [1, 0];
  const rough = highest / 5;
  const size = 10 ** Math.floor(Math.log10(rough));
  const step = (STEPS.find((step) => step * size >= rough) ?? 10) * size;
  const steps = Math.ceil(highest / step);
  return Array.from({ length: steps + 1 }, (_, index) => (steps - index) * step);
}

const label = (day: string, parts: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { ...parts, timeZone: "UTC" }).format(
    new Date(`${day}T00:00:00Z`)
  );

/** What is below each group of bars: "5 Jan" for a week, "Jan" for a month. */
export function bucketLabels(
  starts: readonly string[],
  granularity: "week" | "month"
): string[] {
  const years = new Set(starts.map((day) => day.slice(0, 4))).size > 1;
  return starts.map((day) =>
    granularity === "week"
      ? label(day, { day: "numeric", month: "short" })
      : label(day, { month: "short", ...(years && { year: "2-digit" }) })
  );
}
