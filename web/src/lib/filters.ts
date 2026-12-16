/** The query parameters the filters of a list use, for `useList`. */
export const DATE_FILTERS = ["dateFrom", "dateTo"] as const;

/** Those of quotes, invoices and orders. */
export const DOCUMENT_FILTERS = [
  "status",
  "currency",
  ...DATE_FILTERS,
] as const;
