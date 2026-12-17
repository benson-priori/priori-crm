/**
 * How amounts and dates are written: the organisation's settings, and the
 * person's own where the organisation allows it. The OrganisationProvider
 * sets them before any page renders.
 */
export interface Formats {
  locale: string;
  timeZone: string;
  dateStyle: "default" | "day_month_year" | "month_day_year" | "numeric" | "iso";
  currencyDisplay: "default" | "symbol" | "code";
  clock: "locale" | "12h" | "24h";
}

const DEFAULTS: Formats = {
  locale: "en-KE",
  timeZone: "Africa/Nairobi",
  dateStyle: "default",
  currencyDisplay: "default",
  clock: "locale",
};

let current = DEFAULTS;

export function setFormats(formats: Formats | null): void {
  current = formats ? { ...formats, locale: knownLocale(formats.locale) } : DEFAULTS;
}

function knownLocale(locale: string): string {
  try {
    return Intl.NumberFormat.supportedLocalesOf([locale])[0] ?? DEFAULTS.locale;
  } catch {
    return DEFAULTS.locale;
  }
}

/* Amounts */

const SYMBOLS: Record<string, string> = { KES: "Ksh", USD: "$" };

function currencyLabel(currency: string): string {
  if (current.currencyDisplay === "code") return currency;
  if (current.currencyDisplay === "symbol") return SYMBOLS[currency] ?? currency;
  return currency === "KES" ? "Ksh" : currency;
}

/** The API sends amounts as decimal strings; some older fields are numbers. */
export type Amount = string | number;

export interface MoneyParts {
  label: string;
  figure: string;
}

/** An amount and its currency, apart so a screen can style the label. */
export function moneyParts(amount: Amount, currency: string): MoneyParts {
  return {
    label: currencyLabel(currency.toUpperCase()),
    figure: Number(amount).toLocaleString(current.locale, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }),
  };
}

export function formatMoney(amount: Amount, currency: string): string {
  const { label, figure } = moneyParts(amount, currency);
  return `${label} ${figure}`;
}

export function formatNumber(value: number): string {
  return value.toLocaleString(current.locale);
}

/** "12K" or "1.5M": short enough for the axis of a chart. */
export const shortNumber = (value: number): string =>
  new Intl.NumberFormat(current.locale, {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);

/* Dates. A calendar date is "2026-12-16"; a time is a full timestamp. */

const DAY_MS = 86_400_000;

function calendarDay(value: string): Date | null {
  let day = value;
  if (value.length > 10) {
    // A timestamp falls on the day it is in the screen's time zone.
    const time = new Date(value);
    if (Number.isNaN(time.getTime())) return null;
    day = new Intl.DateTimeFormat("en-CA", {
      timeZone: current.timeZone,
    }).format(time);
  }
  const date = new Date(`${day}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(value: string): string {
  const date = calendarDay(value);
  if (!date) return value;
  if (current.dateStyle === "iso") return date.toISOString().slice(0, 10);
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      day: "2-digit",
      month: current.dateStyle === "numeric" ? "2-digit" : "short",
      year: "numeric",
      timeZone: "UTC",
    })
      .formatToParts(date)
      .map(({ type, value: part }) => [type, part])
  );
  const { day = "", year = "" } = parts;
  // Some versions of the language data write "Sept".
  const month = (parts.month ?? "").slice(0, 3);
  switch (current.dateStyle) {
    case "numeric":
      return `${day}/${month}/${year}`;
    case "month_day_year":
      return `${month} ${day}, ${year}`;
    case "day_month_year":
      return `${day} ${month} ${year}`;
    default:
      return `${Number(day)} ${month} ${year}`;
  }
}

/** "16 Dec 2026, 14:05", in the screen's time zone. */
export function formatDateTime(value: string): string {
  const time = new Date(value);
  if (Number.isNaN(time.getTime())) return value;
  const clock = new Intl.DateTimeFormat(current.locale, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: current.timeZone,
    ...(current.clock === "locale" ? {} : { hour12: current.clock === "12h" }),
  }).format(time);
  return `${formatDate(value)}, ${clock}`;
}

/** Whole days from one calendar date to another; negative when it is past. */
export function daysBetween(from: string, to: string): number {
  return Math.round(
    (Date.parse(`${to.slice(0, 10)}T00:00:00Z`) -
      Date.parse(`${from.slice(0, 10)}T00:00:00Z`)) /
      DAY_MS
  );
}

/** The calendar date a number of days after another. */
export function addDays(date: string, days: number): string {
  const day = new Date(`${date}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  return Number.isNaN(day.getTime()) ? date : day.toISOString().slice(0, 10);
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`;
}

/** "Acme Trading Ltd" is AT, "Amina" is A. */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  return words
    .slice(0, 2)
    .map((word) => [...word][0] ?? "")
    .join("")
    .toUpperCase();
}
