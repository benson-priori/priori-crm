/**
 * A statement as the screens show it, the same for customers and vendors:
 * documents raise what is owed and payments lower it. The API works out every
 * figure; this only names them alike. Amounts stay text.
 */

/** A document or a payment in the period. */
export interface StatementEntry {
  key: string;
  date: string;
  /** Its own number, such as INV-0001 or PMT-0001. */
  reference: string;
  detail: string | null;
  /** What it adds to the account, or null for a payment. */
  charge: string | null;
  payment: string | null;
  /** The balance after it. */
  balance: string;
  /** The document itself, or the one a payment is for. */
  document: { id: string; reference: string } | null;
}

/** A document that is not paid in full on the last day. */
export interface OpenDocument {
  id: string;
  reference: string;
  date: string;
  dueDate: string;
  total: string;
  balance: string;
}

/** An account in one currency. Two of them are never added up. */
export interface StatementAccount {
  currency: string;
  opening: string;
  charged: string;
  paid: string;
  closing: string;
  entries: readonly StatementEntry[];
  open: readonly OpenDocument[];
  openTotal: string;
  /** Paid above what documents came to. Never spread over the open ones. */
  credit: string;
  /** The late part of the closing balance, after credit. */
  overdue: string;
  ageing: Ageing;
  /** `openTotal` less `credit` is the closing balance. */
  reconciled: boolean;
}

/** What is open, by days past its due date. */
export interface Ageing {
  current: string;
  days_1_30: string;
  days_31_60: string;
  days_61_90: string;
  over_90: string;
}

export const AGEING: readonly { bucket: keyof Ageing; label: string }[] = [
  { bucket: "current", label: "Not yet due" },
  { bucket: "days_1_30", label: "1–30 days" },
  { bucket: "days_31_60", label: "31–60 days" },
  { bucket: "days_61_90", label: "61–90 days" },
  { bucket: "over_90", label: "Over 90 days" },
];

/** A statement: which one, its period, and an account per currency. */
export interface StatementData {
  number: string;
  from: string;
  to: string;
  accounts: readonly StatementAccount[];
}

/** The words that differ between a customer's and a vendor's statement. */
export interface StatementWords {
  /** What documents add up to, such as "Invoiced". */
  charged: string;
  /** One document, in the middle of a sentence. */
  noun: string;
  /** Above a column of documents. */
  document: string;
  open: string;
  /** Shown in place of the open documents when there are none. */
  nothingOpen: string;
  /** What is owed at the end. */
  closing: string;
  credit: string;
  /** Below the closing balance when it is below zero. */
  inCredit: string;
}
