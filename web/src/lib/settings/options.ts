/** The choices in Settings and My preferences. */
import type { Formats } from "../formats.ts";

export interface Option<V extends string = string> {
  value: V;
  label: string;
}

export const LOCALES: readonly Option[] = [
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
];

/** The options, and the value in use when it is not one of them. */
export function withCurrent(
  options: readonly Option[],
  current: string | null
): readonly Option[] {
  return !current || options.some(({ value }) => value === current)
    ? options
    : [{ value: current, label: current }, ...options];
}

export const optionLabel = (
  options: readonly Option[],
  value: string
): string => options.find((option) => option.value === value)?.label ?? value;

export function timeZones(): Option[] {
  return Intl.supportedValuesOf("timeZone").map((zone) => ({
    value: zone,
    label: zone.replaceAll("_", " "),
  }));
}

export const DATE_STYLES: readonly Option<Formats["dateStyle"]>[] = [
  { value: "default", label: "Standard: 5 Sep 2026, and Sep 05, 2026 on documents" },
  { value: "day_month_year", label: "05 Sep 2026" },
  { value: "month_day_year", label: "Sep 05, 2026" },
  { value: "numeric", label: "05/09/2026" },
  { value: "iso", label: "2026-09-05" },
];

export const CURRENCY_DISPLAYS: readonly Option<Formats["currencyDisplay"]>[] = [
  { value: "default", label: "Standard: Ksh 1,250.00 and USD 99.00" },
  { value: "symbol", label: "Symbol: Ksh 1,250.00 and $ 99.00" },
  { value: "code", label: "Code: KES 1,250.00 and USD 99.00" },
];

export const CLOCKS: readonly Option<Formats["clock"]>[] = [
  { value: "locale", label: "As usual for the language" },
  { value: "12h", label: "12-hour (2:30 pm)" },
  { value: "24h", label: "24-hour (14:30)" },
];

export const WEEK_STARTS: readonly Option<"monday" | "sunday" | "saturday">[] = [
  { value: "monday", label: "Monday" },
  { value: "sunday", label: "Sunday" },
  { value: "saturday", label: "Saturday" },
];

export const MONTHS: readonly Option[] = Array.from({ length: 12 }, (_, month) => ({
  value: String(month + 1),
  label: new Intl.DateTimeFormat("en-GB", { month: "long", timeZone: "UTC" }).format(
    Date.UTC(2026, month)
  ),
}));
