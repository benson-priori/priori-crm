/** The query parameters the filters of a list use, for `useList`. */
export const DATE_FILTERS = ["dateFrom", "dateTo"] as const;

/** One status is a tab; several come from a figure somewhere else. */
export const STATUS_FILTERS = ["status", "statuses"] as const;

/** For invoices and expenses, which have a due date. */
export const DUE_FILTERS = ["dueDateFrom", "dueDateTo"] as const;

/** Those of quotes, invoices and orders. */
export const DOCUMENT_FILTERS = [
  ...STATUS_FILTERS,
  "currency",
  ...DATE_FILTERS,
] as const;
