import { useKept } from "@/hooks/useKept";
import { useReportChoice } from "@/hooks/useReportChoice";
import { useResource } from "@/hooks/useResource";
import { reportQuery } from "@/lib/reports/choice";
import {
  getReport,
  type ReportPath,
  type ReportPeriod,
} from "@/services/reports";

/**
 * A report for the period, comparison and currency in the address, and for
 * one customer or vendor when `party` names their filter.
 */
export function useReport<T extends { period: ReportPeriod; currency: string }>(
  path: ReportPath,
  party?: "customerId" | "vendorId"
) {
  const state = useReportChoice();
  const { choice, problem, filter } = state;
  const narrowed = party && { [party]: filter(party) };
  const query = { ...reportQuery(choice), ...narrowed };
  const loaded = useResource(
    problem ? null : `${path}?${JSON.stringify(query)}`,
    (signal) => getReport<T>(path, query, signal)
  );
  const shown = useKept(loaded.data, path);
  const { date_from, date_to, comparison } = shown?.period ?? {};
  return {
    ...state,
    path,
    loaded,
    /** What is on the screen: the last one while another is on its way. */
    shown,
    refreshing: !loaded.data,
    /** The days it covers, to find the same records in a list. */
    days: { dateFrom: date_from, dateTo: date_to, currency: shown?.currency },
    /**
     * The very report on the screen, for its files and its transactions,
     * even if the day changes meanwhile.
     */
    exact: {
      range: "custom",
      dateFrom: date_from,
      dateTo: date_to,
      compare: comparison,
      currency: shown?.currency,
      ...narrowed,
    },
  };
}

export type Report<T extends { period: ReportPeriod; currency: string }> =
  ReturnType<typeof useReport<T>>;
