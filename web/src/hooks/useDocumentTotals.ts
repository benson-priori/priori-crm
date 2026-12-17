import { useWatch, type Control } from "react-hook-form";

import { useTotals } from "@/hooks/useTotals";
import {
  toCalculation,
  type DocumentForm,
  type DocumentValues,
} from "@/lib/documents/form";
import type { DocumentPath } from "@/services/documents";

/** The totals of a document while it is typed. */
export function useDocumentTotals(
  path: DocumentPath,
  control: Control<DocumentForm, unknown, DocumentValues>,
  vatRate: string | null
) {
  const form = useWatch({ control }) as DocumentForm;
  return useTotals(path, toCalculation(form, vatRate));
}
