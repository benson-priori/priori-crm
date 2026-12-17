/** Ready-made periods for the dates of a list. */
import type { Option } from "./settings/options.ts";

const LABELS = {
  month: "This month",
  "last-month": "Last month",
  quarter: "This quarter",
  year: "This year",
  "12-months": "Last 12 months",
} as const;

export type Period = keyof typeof LABELS;

export const PERIODS = Object.entries(LABELS).map(([value, label]) => ({
  value,
  label,
})) as readonly Option<Period>[];

const iso = (year: number, month: number, day: number) =>
  new Date(Date.UTC(year, month, day)).toISOString().slice(0, 10);

/**
 * Its first and last day. `today` is the organisation's own date, and its
 * quarters and years start in `firstMonth` (Settings › Formats), as in the
 * reports.
 */
export function periodDates(
  period: Period,
  today: string,
  firstMonth = 1
): { dateFrom: string; dateTo: string } {
  const [year = 0, month = 1, day = 1] = today.split("-").map(Number);
  const at = month - 1;
  /** Whole months of the financial year before this one. */
  const past = (month - firstMonth + 12) % 12;
  switch (period) {
    case "month":
      return { dateFrom: iso(year, at, 1), dateTo: iso(year, at + 1, 0) };
    case "last-month":
      return { dateFrom: iso(year, at - 1, 1), dateTo: iso(year, at, 0) };
    case "quarter": {
      const first = at - (past % 3);
      return { dateFrom: iso(year, first, 1), dateTo: iso(year, first + 3, 0) };
    }
    case "year": {
      const first = at - past;
      return { dateFrom: iso(year, first, 1), dateTo: iso(year, first + 12, 0) };
    }
    case "12-months": {
      // 29 February a year ago was the 28th.
      const last = new Date(Date.UTC(year - 1, at + 1, 0)).getUTCDate();
      return {
        dateFrom: iso(year - 1, at, Math.min(day, last) + 1),
        dateTo: today,
      };
    }
  }
}

/** Which of them two dates are, if any. */
export const periodOf = (
  from: string | undefined,
  to: string | undefined,
  today: string,
  firstMonth = 1
): Period | undefined =>
  PERIODS.find(({ value }) => {
    const dates = periodDates(value, today, firstMonth);
    return dates.dateFrom === from && dates.dateTo === to;
  })?.value;
