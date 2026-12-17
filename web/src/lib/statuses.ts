/**
 * The words and tone of every status the API sends. One place, so a status
 * reads the same in a list, on its record and on the dashboard.
 */
import type { Schema } from "./schema.ts";

export type Tone = "neutral" | "info" | "accent" | "ok" | "warn" | "bad";

export interface StatusLook {
  label: string;
  tone: Tone;
}

const look = (label: string, tone: Tone): StatusLook => ({ label, tone });

interface StatusTypes {
  invoice: Schema<"InvoiceStatus">;
  quote: Schema<"QuoteStatus">;
  expense: Schema<"ExpenseStatus">;
  purchaseOrder: Schema<"PurchaseOrderStatus">;
  salesQuote: Schema<"SalesQuoteDisplayStatus">;
  onboarding: Schema<"OnboardingStatus">;
  company: Schema<"CompanyStatus">;
  product: Schema<"ProductStatus">;
}

export type StatusKind = keyof StatusTypes;
export type StatusOf<K extends StatusKind> = StatusTypes[K];

// Checked against the contract: a status added to the API fails the build here.
export const STATUSES: {
  [K in StatusKind]: Record<StatusTypes[K], StatusLook>;
} = {
  invoice: {
    draft: look("Draft", "neutral"),
    sent: look("Sent", "info"),
    partial: look("Partially paid", "warn"),
    paid: look("Paid", "ok"),
    overdue: look("Overdue", "bad"),
    canceled: look("Cancelled", "neutral"),
  },
  quote: {
    draft: look("Draft", "neutral"),
    sent: look("Sent", "info"),
    approved: look("Accepted", "accent"),
    invoiced: look("Invoiced", "ok"),
    expired: look("Expired", "warn"),
  },
  expense: {
    pending: look("Unpaid", "info"),
    partial: look("Partially paid", "warn"),
    paid: look("Paid", "ok"),
    overdue: look("Overdue", "bad"),
    canceled: look("Cancelled", "neutral"),
  },
  purchaseOrder: {
    draft: look("Draft", "neutral"),
    pending: look("Pending approval", "warn"),
    approved: look("Approved", "accent"),
    sent: look("Sent", "info"),
    partial: look("Partially received", "warn"),
    received: look("Received", "ok"),
    canceled: look("Cancelled", "neutral"),
  },
  salesQuote: {
    draft: look("Draft", "neutral"),
    sent: look("Sent", "info"),
    expired: look("Expired", "warn"),
    accepted: look("Accepted", "accent"),
    declined: look("Declined", "bad"),
    synced: look("Synced", "ok"),
  },
  onboarding: {
    not_started: look("Not started", "neutral"),
    in_progress: look("In progress", "info"),
    waiting: look("Waiting on customer", "warn"),
    done: look("Completed", "ok"),
  },
  company: {
    prospect: look("Prospect", "neutral"),
    onboarding: look("Onboarding", "info"),
    customer: look("Customer", "ok"),
  },
  product: {
    active: look("Active", "ok"),
    inactive: look("Inactive", "neutral"),
  },
};

/** A status newer than this build still shows, as the API wrote it. */
export function statusLook(kind: StatusKind, status: string): StatusLook {
  const looks: Partial<Record<string, StatusLook>> = STATUSES[kind];
  return looks[status] ?? look(status, "neutral");
}

const PARTY: Record<string, StatusLook> = {
  active: look("Active", "ok"),
  inactive: look("Inactive", "neutral"),
  deleted: look("Deleted", "bad"),
};

/**
 * Of a customer or a vendor. The API types it as plain text, so it is not in
 * the table above.
 */
export const partyStatus = (status: string): StatusLook =>
  PARTY[status] ?? look(status, "neutral");

/** With something left to pay. */
export const UNPAID = {
  invoice: ["sent", "partial", "overdue"],
  expense: ["pending", "partial", "overdue"],
} as const satisfies { [K in StatusKind]?: readonly StatusOf<K>[] };

/** What the reports add up: not drafts, nor what was cancelled. */
export const COUNTED = {
  invoice: [...UNPAID.invoice, "paid"],
  expense: [...UNPAID.expense, "paid"],
} as const satisfies { [K in StatusKind]?: readonly StatusOf<K>[] };
