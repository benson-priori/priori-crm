/**
 * Choices for Settings › Locale and formats and My preferences.
 */

import type { CurrencyDisplay, DateStyle } from "@/lib/formats";

export const LOCALE_OPTIONS = [
  { value: "en-KE", label: "English (Kenya)" },
  { value: "en-GB", label: "English (United Kingdom)" },
  { value: "en-US", label: "English (United States)" },
  { value: "en-UG", label: "English (Uganda)" },
  { value: "en-TZ", label: "English (Tanzania)" },
  { value: "en-RW", label: "English (Rwanda)" },
  { value: "en-ZA", label: "English (South Africa)" },
  { value: "sw-KE", label: "Kiswahili (Kenya)" },
  { value: "fr-FR", label: "Français (France)" },
  { value: "de-DE", label: "Deutsch (Deutschland)" },
  { value: "ar-AE", label: "العربية (الإمارات)" },
] as const;

function supportedTimeZones(): string[] {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return ["Africa/Nairobi", "UTC"];
  }
}

/** Every IANA time zone the browser knows, with the current one kept. */
export function timeZoneOptions(current?: string): { value: string; label: string }[] {
  const known = supportedTimeZones();
  const zones = current && !known.includes(current) ? [current, ...known] : known;
  return zones.map((zone) => ({ value: zone, label: zone.replaceAll("_", " ") }));
}

export const DATE_STYLE_OPTIONS: ReadonlyArray<{
  value: DateStyle;
  label: string;
  example: string;
}> = [
  {
    value: "default",
    label: "As today",
    example: "Screens show 5 Sep 2026; documents show Sep 05, 2026",
  },
  { value: "day_month_year", label: "Day month year", example: "05 Sep 2026" },
  { value: "month_day_year", label: "Month day, year", example: "Sep 05, 2026" },
  { value: "numeric", label: "Numeric", example: "05/09/2026" },
  { value: "iso", label: "ISO", example: "2026-09-05" },
];

export const CURRENCY_DISPLAY_OPTIONS: ReadonlyArray<{
  value: CurrencyDisplay;
  label: string;
  example: string;
}> = [
  {
    value: "default",
    label: "As today",
    example: "Ksh 1,250.00 on screen; Ksh or KES on documents",
  },
  { value: "symbol", label: "Symbol", example: "Ksh 1,250.00 · $ 99.00" },
  { value: "code", label: "Code", example: "KES 1,250.00 · USD 99.00" },
];

export const LANDING_PAGE_LABELS: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/sales-desk": "Sales Desk",
  "/customers": "Customers",
  "/quotes": "Quotes",
  "/invoices": "Invoices",
  "/vendors": "Vendors",
  "/expenses": "Expenses",
  "/purchase-orders": "Purchase orders",
  "/reports": "Reports",
};
