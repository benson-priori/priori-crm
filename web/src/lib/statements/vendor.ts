/** A vendor's statement, in the terms every statement screen uses. */
import type { Schema } from "../schema.ts";
import type { StatementData, StatementWords } from "./account.ts";

export type VendorStatement = Omit<
  Schema<"VendorStatement">,
  "vendor" | "generated_at" | "reconciliation_difference"
>;

export const VENDOR_WORDS: StatementWords = {
  charged: "Billed",
  noun: "expense",
  document: "Expense",
  open: "Unpaid expenses",
  nothingOpen: "No expense was unpaid on the last day.",
  closing: "Balance owed",
  credit: "Less vendor credit",
  inCredit: "Paid ahead, nothing to pay",
};

/** The API gives one currency at a time, so there is one account. */
export function vendorStatementData(statement: VendorStatement): StatementData {
  const { summary } = statement;
  return {
    number: statement.statement_number,
    from: statement.period_start,
    to: statement.period_end,
    accounts: [
      {
        currency: statement.currency,
        opening: summary.opening_balance ?? "0.00",
        charged: summary.invoiced_amount ?? "0.00",
        paid: summary.amount_paid ?? "0.00",
        closing: summary.balance_due ?? "0.00",
        entries: statement.transactions
          .filter(({ source_type }) => source_type !== "opening_balance")
          .map((entry, index) => {
            const payment = entry.source_type === "expense_payment";
            return {
              key: String(index),
              date: entry.date,
              reference: entry.reference ?? (payment ? "Payment" : "Expense"),
              detail: entry.detail ?? null,
              charge: payment ? null : entry.amount,
              payment: payment ? entry.payment : null,
              balance: entry.balance,
              document: entry.expense_id
                ? {
                    id: entry.expense_id,
                    reference: entry.expense_reference ?? "",
                  }
                : null,
            };
          }),
        open: statement.outstanding_expenses.map((expense) => ({
          id: expense.expense_id,
          reference: expense.expense_reference,
          date: expense.expense_date,
          dueDate: expense.due_date,
          total: expense.total,
          balance: expense.balance,
        })),
        openTotal: statement.outstanding_total,
        credit: statement.vendor_credit,
        overdue: statement.overdue_amount,
        ageing: statement.ageing,
        reconciled: statement.reconciled,
      },
    ],
  };
}
