import { useSearchParams } from "react-router-dom";

import { useFilters } from "@/hooks/useFilters";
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
  /** Anything else in the address. */
  const { filter, setFilters } = useFilters();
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

  return {
    choice,
    choose,
    problem: reportProblem(choice, context.reportingDate),
    filter,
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
