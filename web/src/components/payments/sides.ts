/** Money that comes in for invoices, and money that goes out for expenses. */
import {
  recordExpensePayment,
  searchPayableExpenses,
} from "@/services/expenses";
import { recordPayment, searchPayable } from "@/services/invoices";
import type { NewPayment, Payable } from "@/services/payments";

export interface PaymentSide {
  /** "Invoice": what is paid. */
  label: string;
  noun: string;
  placeholder: string;
  none: string;
  date: string;
  /** Whose credit a payment above the balance becomes. */
  credit: string;
  search: (
    search: string,
    signal: AbortSignal,
    partyId?: string
  ) => Promise<Payable[]>;
  record: (documentId: string, payment: NewPayment) => Promise<unknown>;
}

export const RECEIVED: PaymentSide = {
  label: "Invoice",
  noun: "invoice",
  placeholder: "Search by number or customer",
  none: "No issued invoice matches.",
  date: "Received on",
  credit: "becomes the customer’s credit.",
  search: searchPayable,
  record: recordPayment,
};

export const PAID: PaymentSide = {
  label: "Expense",
  noun: "expense",
  placeholder: "Search by number or vendor",
  none: "No expense matches.",
  date: "Paid on",
  credit: "becomes your credit with the vendor.",
  search: searchPayableExpenses,
  record: recordExpensePayment,
};
