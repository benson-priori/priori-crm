/**
 * Display formats and screen preferences for the signed-in session.
 *
 * The OrganisationProvider configures these from GET /me/context (the
 * organisation's Locale and formats, plus the person's own locale where the
 * organisation allows it). formatCurrency / formatDate in lib/utils read them,
 * so their many call sites follow the organisation without changes.
 *
 * Every default reproduces what the app printed before settings existed:
 * en-KE numbers, "Ksh" for shillings, "D MMM YYYY" chips.
 */

export type DateStyle =
  | "default"
  | "day_month_year"
  | "month_day_year"
  | "numeric"
  | "iso";

export type CurrencyDisplay = "default" | "symbol" | "code";

/** "locale" writes times the way the locale does. */
export type Clock = "locale" | "12h" | "24h";

export type WeekStart = "monday" | "sunday" | "saturday";

export interface Formats {
  locale: string;
  timeZone: string;
  dateStyle: DateStyle;
  currencyDisplay: CurrencyDisplay;
  rowsPerPage: number;
  clock: Clock;
  firstDayOfWeek: WeekStart;
}

const DEFAULTS: Formats = {
  locale: "en-KE",
  timeZone: "Africa/Nairobi",
  dateStyle: "default",
  currencyDisplay: "default",
  rowsPerPage: 10,
  clock: "locale",
  firstDayOfWeek: "sunday",
};

let current: Formats = DEFAULTS;

/** Apply the session's formats; `null` (signed out) restores the defaults. */
export function configureFormats(next: Partial<Formats> | null): void {
  current = { ...DEFAULTS, ...(next ?? {}) };
}

export function currentFormats(): Formats {
  return current;
}

/** The page size list pages start with (My preferences > Rows per page). */
export function defaultRowsPerPage(): number {
  return current.rowsPerPage;
}

const SYMBOLS: Record<string, string> = { USD: "$", KES: "Ksh" };

/** The label written before an amount; "default" keeps the call site's own. */
export function currencyLabel(code: string, fallback: string): string {
  const upper = code.toUpperCase();
  if (current.currencyDisplay === "symbol") return SYMBOLS[upper] ?? upper;
  if (current.currencyDisplay === "code") return upper;
  return fallback;
}

/** A locale Intl accepts; an invalid stored value falls back to en-KE. */
export function safeLocale(locale = current.locale): string {
  try {
    return Intl.NumberFormat.supportedLocalesOf([locale]).length ? locale : DEFAULTS.locale;
  } catch {
    return DEFAULTS.locale;
  }
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/**
 * Write a calendar date in the organisation's style, or `fallback()` when it
 * keeps the default. Uses UTC parts: callers pass calendar dates.
 */
export function styledDate(date: Date, fallback: () => string): string {
  const day = date.getUTCDate();
  const month = date.getUTCMonth();
  const year = date.getUTCFullYear();
  const pad = (n: number) => String(n).padStart(2, "0");
  switch (current.dateStyle) {
    case "day_month_year":
      return `${pad(day)} ${MONTHS[month]} ${year}`;
    case "month_day_year":
      return `${MONTHS[month]} ${pad(day)}, ${year}`;
    case "numeric":
      return `${pad(day)}/${pad(month + 1)}/${year}`;
    case "iso":
      return `${year}-${pad(month + 1)}-${pad(day)}`;
    default:
      return fallback();
  }
}

/**
 * The calendar day a value falls on, as a UTC-midnight Date for styledDate.
 * A plain date ("2026-09-28") is that day; a timestamp is the day it falls
 * on in the screen time zone, so 22:30 UTC shows as the next day in Nairobi.
 */
export function calendarDay(value: string, date: Date): Date {
  if (value.length <= 10) return date;
  try {
    const day = new Intl.DateTimeFormat("en-CA", {
      timeZone: current.timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(date);
    return new Date(`${day}T00:00:00Z`);
  } catch {
    return date;
  }
}

/** The 12- or 24-hour clock the organisation or person chose, if any. */
export function hourCycle(): { hour12?: boolean } {
  if (current.clock === "12h") return { hour12: true };
  if (current.clock === "24h") return { hour12: false };
  return {};
}

/** Day index (0 = Sunday) calendars start their weeks on. */
export function weekStartIndex(): number {
  return { sunday: 0, monday: 1, saturday: 6 }[current.firstDayOfWeek] ?? 0;
}

/** A timestamp in the person's screen time zone, e.g. "28 Sep 2026, 14:05". */
export function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return new Intl.DateTimeFormat(safeLocale(), {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: current.timeZone,
      ...hourCycle(),
    }).format(date);
  } catch {
    return date.toISOString();
  }
}
