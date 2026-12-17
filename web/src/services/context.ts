/**
 * The signed-in person and their organisation (`GET /me/context`).
 *
 * The contract leaves the settings inside it untyped, so the parts the app
 * uses are checked here. A value it does not know becomes the default.
 */
import { z } from "zod";

import { apiGet } from "@/lib/api";
import type { Schema } from "@/lib/schema";

const locale = z.object({
  dateStyle: z
    .enum(["default", "day_month_year", "month_day_year", "numeric", "iso"])
    .catch("default"),
  currencyDisplay: z.enum(["default", "symbol", "code"]).catch("default"),
  fiscalYearStartMonth: z.number().int().min(1).max(12).catch(1),
});

const screen = z.object({
  locale: z.string().catch("en-KE"),
  timeZone: z.string().catch("Africa/Nairobi"),
  clock: z.enum(["locale", "12h", "24h"]).catch("locale"),
});

const preferences = z.object({
  textSize: z.number().min(50).max(200).catch(100),
  reducedMotion: z.boolean().catch(false),
  density: z.enum(["comfortable", "compact"]).catch("comfortable"),
  rowsPerPage: z.number().int().min(1).max(100).catch(10),
  landingPage: z.string().catch("/dashboard"),
});

const rate = z.union([z.string(), z.number()]).transform(String).nullable().catch(null);

const money = z.object({
  reportingCurrency: z.string().catch("KES"),
  kesPerUsd: rate,
});

const currencies = z.object({
  currencies: z
    .array(z.object({ code: z.string(), enabled: z.boolean(), kesRate: rate }))
    .catch([]),
});

const days = z.number().int().min(0).catch(30);
const terms = z.string().nullable().catch(null);

const documents = z.object({
  invoiceDueDays: days,
  quoteValidDays: days,
  expenseDueDays: days,
  invoiceTerms: terms,
  quoteTerms: terms,
  purchaseOrderTerms: terms,
});

type Raw = Schema<"SessionContext">;

export interface SessionContext
  extends Pick<
    Raw,
    | "user"
    | "organisation"
    | "enabledModules"
    | "reportingDate"
    | "settingsVersion"
  > {
  organisations: Schema<"ContextMembership">[];
  locale: z.infer<typeof locale>;
  screen: z.infer<typeof screen>;
  preferences: z.infer<typeof preferences>;
  /** What reports and the dashboard open in. */
  reportingCurrency: string;
  /** The currencies something new can be in. Never add amounts across them. */
  currencies: string[];
  /** Those and the ones turned off, which older records can still be in. */
  allCurrencies: string[];
  /** Shillings for one unit of each currency, from Settings. */
  kesRates: Readonly<Record<string, string>>;
  /** What new documents start with. */
  documents: z.infer<typeof documents>;
}

export async function getSessionContext(
  signal?: AbortSignal
): Promise<SessionContext> {
  const raw = await apiGet<Raw>("me/context", undefined, signal);
  const { reportingCurrency, kesPerUsd } = money.parse(raw.money ?? {});
  const listed = currencies.parse(raw.currencies ?? {}).currencies;
  const rates = listed.map(({ code, kesRate }) => [
    code,
    // The dollar's rate is kept with the prices that use it.
    code === "USD" ? kesPerUsd : kesRate,
  ]);
  return {
    user: raw.user,
    organisation: raw.organisation,
    organisations: raw.organisations ?? [],
    enabledModules: raw.enabledModules,
    reportingDate: raw.reportingDate,
    settingsVersion: raw.settingsVersion,
    locale: locale.parse(raw.locale),
    screen: screen.parse(raw.screen),
    preferences: preferences.parse(raw.preferences),
    reportingCurrency,
    currencies: listed.filter(({ enabled }) => enabled).map(({ code }) => code),
    allCurrencies: listed.map(({ code }) => code),
    kesRates: Object.fromEntries(rates.filter(([, value]) => value)) as Record<
      string,
      string
    >,
    documents: documents.parse(raw.documents ?? {}),
  };
}
