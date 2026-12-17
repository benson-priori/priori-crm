import { useSearchParams } from "react-router-dom";

import { withFilters, type FilterChanges } from "@/lib/query";
import {
  readReportChoice,
  reportProblem,
  writeReportChoice,
  type ReportChoice,
} from "@/lib/reports/choice";
import { useOrganisation } from "@/providers/organisation-context";

/** What a report or the dashboard shows, in the page's address. */
export function useReportChoice() {
  const { context } = useOrganisation();
  const [address, setAddress] = useSearchParams();
  const choice = readReportChoice(
    address,
    context.allCurrencies,
    context.reportingCurrency
  );

  const choose = (changes: Partial<ReportChoice>) =>
    setAddress(
      (previous) =>
        writeReportChoice(
          previous,
          { ...choice, ...changes },
          context.reportingCurrency
        ),
      { replace: true }
    );

  /** Change anything else in the address; undefined removes it. */
  const setFilters = (changes: FilterChanges) =>
    setAddress((previous) => withFilters(previous, changes), { replace: true });

  return {
    choice,
    choose,
    problem: reportProblem(choice, context.reportingDate),
    filter: (name: string) => address.get(name) ?? undefined,
    setFilters,
    /** The same choice in the address of another report. */
    carried: Object.fromEntries(
      writeReportChoice(
        new URLSearchParams(),
        choice,
        context.reportingCurrency
      )
    ),
  };
}
