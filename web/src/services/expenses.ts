/** Expenses (bills), and the payments on them. */
import { apiFile, apiGet, apiSend, type Query } from "@/lib/api";
import type { Schema } from "@/lib/schema";
import { UNPAID } from "@/lib/statuses";
import {
  payable,
  type NewPayment,
  type Payable,
  type PaymentTotal,
} from "@/services/payments";

export type Expense = Schema<"ExpenseResponse">;
export type ExpenseRow = Schema<"ExpenseSummary">;
export type ExpenseCounts = Schema<"ExpenseStatusCounts">;
export type ExpenseTotals = Schema<"ExpenseTotals">;
export type ExpenseSpending = Schema<"ExpenseSpending">;
/** A payment in a list, with its expense and vendor. */
export type ExpensePaymentRow = Schema<"VendorPayment">;

/** The API takes no larger file on an expense. */
export const EXPENSE_FILE_MEGABYTES = 1.5;

export const getExpense = (id: string, signal?: AbortSignal) =>
  apiGet<Expense>(`expenses/${id}`, undefined, signal);

export const getExpenseCounts = (query: Query, signal?: AbortSignal) =>
  apiGet<ExpenseCounts>("expenses/counts", query, signal);

/** What is owed, per currency. */
export const getExpenseTotals = (query: Query, signal?: AbortSignal) =>
  apiGet<ExpenseTotals[]>("expenses/totals", query, signal);

/** What was spent, per currency. Only for managers and admins. */
export const getExpenseSpending = (query: Query, signal?: AbortSignal) =>
  apiGet<ExpenseSpending[]>("expenses/spending", query, signal);

export const createExpense = (expense: Schema<"ExpenseCreate">) =>
  apiSend<Expense>("POST", "expenses", expense);

export const updateExpense = (
  { id, version }: Pick<Expense, "id" | "version">,
  changes: Schema<"ExpenseUpdate">
) =>
  apiSend<Expense>("PUT", `expenses/${id}`, changes, {
    expectedVersion: version,
  });

export const cancelExpense = (id: string) =>
  apiSend<Expense>("POST", `expenses/${id}/cancel`);

export const duplicateExpense = (id: string) =>
  apiSend<Expense>("POST", `expenses/${id}/duplicate`);

/** Shillings for one unit of its currency. Null uses the rate in Settings. */
export const setExpenseRate = (
  { id, version }: Pick<Expense, "id" | "version">,
  exchangeRate: string | null
) =>
  apiSend<Expense>(
    "PUT",
    `expenses/${id}/exchange-rate`,
    { exchangeRate } satisfies Schema<"ExchangeRateUpdate">,
    { expectedVersion: version }
  );

/** A vendor's expenses that are still to be paid, the earliest due first. */
export async function getUnpaidExpenses(
  vendorId: string,
  signal: AbortSignal
): Promise<ExpenseRow[]> {
  const { items } = await apiGet<{ items: ExpenseRow[] }>(
    "expenses",
    { vendorId, statuses: UNPAID.expense, per_page: 100 },
    signal
  );
  return items.sort((a, b) => a.due_date.localeCompare(b.due_date));
}

/* Payments */

export const toPayableExpense = (
  expense: Pick<
    ExpenseRow,
    "id" | "expense_reference" | "currency" | "balance_due" | "expense_date"
  > & { vendor_name?: string }
): Payable =>
  payable({
    id: expense.id,
    reference: expense.expense_reference,
    party: expense.vendor_name,
    currency: expense.currency,
    balance: expense.balance_due,
    date: expense.expense_date,
  });

export async function searchPayableExpenses(
  search: string,
  signal: AbortSignal,
  vendorId?: string
): Promise<Payable[]> {
  const { items } = await apiGet<{ items: ExpenseRow[] }>(
    "expenses",
    { search, vendorId, statuses: UNPAID.expense, per_page: 20 },
    signal
  );
  return items.map(toPayableExpense);
}

export const recordExpensePayment = (expenseId: string, payment: NewPayment) =>
  apiSend<Schema<"ExpensePaymentResponse">>(
    "POST",
    `expenses/${expenseId}/payments`,
    payment
  );

/** Take back a payment recorded by mistake. It stays in the history. */
export const voidExpensePayment = (
  expenseId: string,
  paymentId: string,
  reason: string
) =>
  apiSend<Expense>("POST", `expenses/${expenseId}/payments/${paymentId}/void`, {
    reason,
  } satisfies Schema<"PaymentVoid">);

/** Only for managers and admins. */
export const getExpensePaymentTotals = (query: Query, signal?: AbortSignal) =>
  apiGet<PaymentTotal[]>("expenses/payments/totals", query, signal);

export async function getLastPayment(
  vendorId: string,
  signal: AbortSignal
): Promise<ExpensePaymentRow | undefined> {
  const { items } = await apiGet<{ items: ExpensePaymentRow[] }>(
    "expenses/payments",
    { vendorId, per_page: 1 },
    signal
  );
  return items[0];
}

export const getExpensePdf = (id: string, signal?: AbortSignal) =>
  apiFile(`expenses/${id}/pdf`, undefined, signal);
