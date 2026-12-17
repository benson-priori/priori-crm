/** A customer's statement, in the terms every statement screen uses. */
import type { Schema } from "../schema.ts";
import type {
  StatementAccount,
  StatementData,
  StatementWords,
} from "./account.ts";

export type CustomerStatement = Pick<
  Schema<"CustomerStatement">,
  "statement_number" | "period_start" | "period_end" | "sections"
>;

export const CUSTOMER_WORDS: StatementWords = {
  charged: "Invoiced",
  noun: "invoice",
  document: "Invoice",
  open: "Unpaid invoices",
  nothingOpen: "No invoice was unpaid on the last day.",
  closing: "Balance due",
  credit: "Less customer credit",
  inCredit: "In credit, nothing to pay",
};

function toAccount(
  section: Schema<"CustomerStatementSection">
): StatementAccount {
  const { summary } = section;
  return {
    currency: section.currency,
    opening: summary.opening_balance,
    charged: summary.invoiced_amount,
    paid: summary.amount_paid,
    closing: summary.balance_due,
    entries: section.transactions
      .filter(({ source_type }) => source_type !== "opening_balance")
      .map((entry, index) => {
        const payment = entry.source_type === "payment";
        return {
          key: String(index),
          date: entry.date,
          // Payments from before they had numbers have none.
          reference: entry.reference ?? (payment ? "Payment" : "Invoice"),
          detail: entry.detail ?? null,
          charge: payment ? null : entry.amount,
          payment: payment ? entry.payment : null,
          balance: entry.balance,
          document: entry.invoice_id
            ? { id: entry.invoice_id, reference: entry.invoice_number ?? "" }
            : null,
        };
      }),
    open: section.outstanding_invoices.map((invoice) => ({
      id: invoice.invoice_id,
      reference: invoice.invoice_number,
      date: invoice.invoice_date,
      dueDate: invoice.due_date,
      total: invoice.total,
      balance: invoice.balance,
    })),
    openTotal: section.outstanding_total,
    credit: section.customer_credit,
    overdue: section.overdue_amount,
    ageing: section.ageing,
    reconciled: section.reconciled,
  };
}

export const customerStatementData = (
  statement: CustomerStatement
): StatementData => ({
  number: statement.statement_number,
  from: statement.period_start,
  to: statement.period_end,
  accounts: statement.sections.map(toAccount),
});
