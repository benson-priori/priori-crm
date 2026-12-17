/** Money that comes in for invoices, and money that goes out for expenses. */
import { Receipt, ReceiptText, type LucideIcon } from "lucide-react";

import {
  recordExpensePayment,
  searchPayableExpenses,
  voidExpensePayment,
} from "@/services/expenses";
import { recordPayment, searchPayable, voidPayment } from "@/services/invoices";
import type { NewPayment, Payable } from "@/services/payments";

export interface PaymentSide {
  /** "Invoice": what is paid. */
  label: string;
  noun: string;
  icon: LucideIcon;
  placeholder: string;
  none: string;
  date: string;
  /** "Received": what those payments are. */
  done: string;
  /** Whose credit a payment above the balance becomes. */
  credit: string;
  /** What voiding a payment does to the balance. */
  undoes: string;
  search: (
    search: string,
    signal: AbortSignal,
    partyId?: string
  ) => Promise<Payable[]>;
  record: (documentId: string, payment: NewPayment) => Promise<unknown>;
  void: (
    documentId: string,
    paymentId: string,
    reason: string
  ) => Promise<unknown>;
}

export const RECEIVED: PaymentSide = {
  label: "Invoice",
  noun: "invoice",
  icon: ReceiptText,
  placeholder: "Search by number or customer",
  none: "No unpaid invoice matches.",
  date: "Received on",
  done: "Received",
  credit: "becomes the customer’s credit.",
  undoes: "The invoice owes the amount again",
  search: searchPayable,
  record: recordPayment,
  void: voidPayment,
};

export const PAID: PaymentSide = {
  label: "Expense",
  noun: "expense",
  icon: Receipt,
  placeholder: "Search by number or vendor",
  none: "No unpaid expense matches.",
  date: "Paid on",
  done: "Paid",
  credit: "becomes your credit with the vendor.",
  undoes: "It is taken off what you have paid the vendor",
  search: searchPayableExpenses,
  record: recordExpensePayment,
  void: voidExpensePayment,
};
