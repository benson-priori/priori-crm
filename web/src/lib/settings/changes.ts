/** What a settings form sends, and where the API's answer belongs. */

/** The same text for the same content, whatever order its fields are in. */
const content = (value: unknown) =>
  JSON.stringify(value, (_, inner: unknown) =>
    inner && typeof inner === "object" && !Array.isArray(inner)
      ? Object.fromEntries(
          Object.entries(inner).sort(([a], [b]) => (a < b ? -1 : 1))
        )
      : inner
  );

const same = (a: unknown, b: unknown) => content(a) === content(b);

/**
 * The fields that differ from what the form opened with. Only these are
 * sent, so a save never puts back what a colleague changed meanwhile.
 */
export function changedFields<T extends object>(
  before: Partial<T>,
  after: T
): Partial<T> {
  return Object.fromEntries(
    Object.entries(after).filter(
      ([field, value]) => !same(value, before[field as keyof T])
    )
  ) as Partial<T>;
}

/** "value.currencies[0].kesRate" is the form's "currencies.0.kesRate". */
export const settingsField = (path: string): string =>
  path.replace(/^value\./, "").replace(/\[(\d+)\]/g, ".$1");

/** Empty text is "not set" in the API. */
export const orNull = (value: string): string | null => value.trim() || null;

/** "0.15" is "15"; the API keeps chances as fractions. */
export function toPercent(fraction: string): string {
  return String(Number((Number(fraction) * 100).toFixed(4)));
}

/** "15" is "0.15". */
export function toFraction(percent: string): string {
  return String(Number((Number(percent) / 100).toFixed(6)));
}

/**
 * Amounts per currency with the form's put in. An empty one is removed, or
 * becomes `empty`; a currency the form does not show keeps its amount.
 */
export function mergeAmounts(
  stored: Readonly<Record<string, string>>,
  entered: Readonly<Record<string, string | null>>,
  empty: string | null = null
): Record<string, string> {
  const merged = new Map(Object.entries(stored));
  for (const [currency, typed] of Object.entries(entered)) {
    const amount = typed ?? (currency in stored ? empty : null);
    if (amount === null) merged.delete(currency);
    else merged.set(currency, Number(amount).toFixed(2));
  }
  return Object.fromEntries(merged);
}

/** Email domains, one per line or separated by commas or spaces. */
export function readDomains(text: string): string[] {
  const domains = text
    .split(/[\s,;]+/)
    .map((domain) => domain.trim().toLowerCase().replace(/^@/, ""))
    .filter(Boolean);
  return [...new Set(domains)];
}
