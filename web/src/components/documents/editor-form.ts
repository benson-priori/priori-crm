import type { UseFormReturn } from "react-hook-form";

import type { DocumentForm, DocumentValues } from "@/lib/documents/form";

export type EditorForm = UseFormReturn<DocumentForm, unknown, DocumentValues>;
