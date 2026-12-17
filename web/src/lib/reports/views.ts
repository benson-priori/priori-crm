export interface ReportView {
  value: string;
  label: string;
  count?: number;
}

/** The table of a report that the address names, or the first one. */
export const viewOf = (
  { filter }: { filter: (name: string) => string | undefined },
  views: readonly ReportView[]
): string =>
  views.find(({ value }) => value === filter("view"))?.value ??
  views[0]?.value ??
  "";
