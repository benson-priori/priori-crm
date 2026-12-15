/**
 * Organisation context + hook.
 *
 * Kept apart from OrganisationProvider so the provider file exports only a
 * component (eslint react-refresh/only-export-components).
 */

import { createContext, useContext } from "react";

import type { DocumentSettings, SessionContext } from "@/services/settingsApi";

export interface OrganisationContextValue {
  /** The signed-in session: organisation, its settings, the person's preferences. */
  context: SessionContext | null;
  loading: boolean;
  error: string | null;
  /** Object URL of the app icon, or null. */
  iconUrl: string | null;
  /** Reload the context now (after a save on this tab). */
  refresh: () => Promise<void>;
  /**
   * Move the session to another of the person's organisations, then open
   * `to` (default: the landing page) there. Every page remounts.
   */
  switchTo: (organisationId: string, to?: string) => Promise<void>;
}

export const OrganisationContext = createContext<OrganisationContextValue | undefined>(
  undefined
);

export function useOrganisation(): OrganisationContextValue {
  const ctx = useContext(OrganisationContext);
  if (ctx === undefined) {
    throw new Error("useOrganisation must be used within an OrganisationProvider");
  }
  return ctx;
}

/** What new documents start with before the organisation changes it (Settings › Documents). */
export const DEFAULT_DOCUMENT_SETTINGS: DocumentSettings = {
  invoiceDueDays: 30,
  quoteValidDays: 30,
  expenseDueDays: 30,
  invoicePrefix: "INV",
  quotePrefix: "QT",
  expensePrefix: "EXP",
  purchaseOrderPrefix: "PO",
  invoiceTerms: null,
  quoteTerms: null,
  purchaseOrderTerms: null,
  invoiceMessage: null,
  quoteMessage: null,
  purchaseOrderMessage: null,
  jurisdiction: "KE",
};

/**
 * The organisation's document settings (days, terms, jurisdiction). Falls
 * back to the defaults outside the provider and while the context loads, so
 * a create form never waits on it.
 */
export function useDocumentSettings(): DocumentSettings {
  const documents = useContext(OrganisationContext)?.context?.documents;
  return { ...DEFAULT_DOCUMENT_SETTINGS, ...documents };
}

/** The days new documents start with (see useDocumentSettings). */
export function useDocumentDays(): DocumentSettings {
  return useDocumentSettings();
}
