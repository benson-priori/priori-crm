/** Query strings, of the API and of the app's own pages. */
export type QueryValue = string | number | boolean | null | undefined;
export type Query = Readonly<
  Record<string, QueryValue | readonly QueryValue[]>
>;

/** "?a=1&b=2". A list repeats its key; empty values are left out. */
export function queryText(query: Query = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item !== null && item !== undefined && item !== "") {
        params.append(key, String(item));
      }
    }
  }
  const text = params.toString();
  return text && `?${text}`;
}

/** A page of the app with its filters set, such as a list behind a figure. */
export const pageAt = (path: string, query?: Query): string =>
  `${path}${queryText(query)}`;

/** Filters to change; undefined, or a list without anything, removes one. */
export type FilterChanges = Record<
  string,
  string | readonly string[] | undefined
>;

/** An address with some filters changed, on the first page of what it shows. */
export function withFilters(
  address: URLSearchParams,
  changes: FilterChanges
): URLSearchParams {
  const next = new URLSearchParams(address);
  next.delete("page");
  for (const [name, value] of Object.entries(changes)) {
    next.delete(name);
    const values = typeof value === "string" ? [value] : (value ?? []);
    for (const item of values) if (item) next.append(name, item);
  }
  return next;
}
