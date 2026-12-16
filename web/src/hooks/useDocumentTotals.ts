import { useState } from "react";
import { useWatch, type Control } from "react-hook-form";

import { useDebounced } from "@/hooks/useDebounced";
import { useResource } from "@/hooks/useResource";
import {
  toCalculation,
  type Calculation,
  type DocumentForm,
  type DocumentValues,
} from "@/lib/documents/form";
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

/** The totals of a document while it is typed, added up by the API. */
export function useDocumentTotals(
  path: DocumentPath,
  control: Control<DocumentForm, unknown, DocumentValues>,
  vatRate: string | null
): LiveTotals {
  const form = useWatch({ control }) as DocumentForm;
  const calculation = toCalculation(form, vatRate);
  const typed = calculation && JSON.stringify(calculation);
  const key = useDebounced(typed);
  const resource = useResource(typed && key, (signal) =>
    calculateTotals(path, JSON.parse(key ?? "") as Calculation, signal)
  );

  // The last answer stays, dimmed, until the next one comes.
  const [shown, setShown] = useState<{ totals: Totals; places: number[] }>();
  if (resource.data && key && shown?.totals !== resource.data) {
    const { places } = JSON.parse(key) as Calculation;
    setShown({ totals: resource.data, places });
  }
  const visible = calculation && !resource.error ? shown : undefined;

  return {
    totals: visible?.totals,
    lineTotal: (place) => {
      const at = visible?.places.indexOf(place) ?? -1;
      return at < 0 ? undefined : visible?.totals.lineTotals[at];
    },
    stale: typed !== key || resource.loading,
    error: resource.error,
  };
}
