import { useWorkedOut } from "@/hooks/useWorkedOut";
import type { Calculation } from "@/lib/documents/form";
import {
  calculateTotals,
  type DocumentPath,
  type Totals,
} from "@/services/documents";

export interface LiveTotals {
  totals: Totals | undefined;
  /** What a line of the form comes to, when that is known. */
  lineTotal: (place: number) => number | undefined;
  /** What is shown is being worked out again. */
  stale: boolean;
  error: unknown;
}

/** What is being typed, added up by the API. Null when there is nothing yet. */
export function useTotals(
  path: DocumentPath,
  calculation: Calculation | null
): LiveTotals {
  const { shown, stale, error } = useWorkedOut(calculation, (asked, signal) =>
    calculateTotals(path, asked, signal)
  );
  return {
    totals: shown?.answer,
    lineTotal: (place) => {
      const at = shown?.asked.places.indexOf(place) ?? -1;
      return at < 0 ? undefined : shown?.answer.lineTotals[at];
    },
    stale,
    error,
  };
}
