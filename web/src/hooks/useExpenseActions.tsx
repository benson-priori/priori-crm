import { Ban, Copy, Download, HandCoins, Pencil } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { ExpenseDialog } from "@/components/expenses/ExpenseDialog";
import { PaymentDialog } from "@/components/payments/PaymentDialog";
import { PAID } from "@/components/payments/sides";
import type { MenuItems } from "@/components/ui/Menu";
import { useAction } from "@/hooks/useAction";
import { isNegative, isZero } from "@/lib/numbers";
import { SECTIONS } from "@/lib/sections";
import { useConfirm } from "@/providers/feedback-context";
import { useOrganisation } from "@/providers/organisation-context";
import { downloadPdf } from "@/services/documents";
import {
  cancelExpense,
  duplicateExpense,
  getExpense,
  toPayableExpense,
  type Expense,
  type ExpenseRow,
} from "@/services/expenses";
import { getVendor, type Vendor } from "@/services/vendors";

export type ActionExpense = Pick<
  ExpenseRow,
  | "id"
  | "expense_reference"
  | "status"
  | "currency"
  | "total_due"
  | "balance_due"
  | "expense_date"
  | "purchase_order_id"
>;

/** What an expense allows now. The API has the same rules and decides. */
function expenseAllows(
  { status, total_due, balance_due }: ActionExpense,
  { manager, vendors }: { manager: boolean; vendors: boolean }
) {
  const live = status !== "canceled";
  return {
    // The form loads who it is from.
    edit: live && status !== "paid" && vendors,
    pay: live && manager && !isZero(balance_due) && !isNegative(balance_due),
    // With a payment on it, it stays.
    cancel: live && manager && balance_due === total_due,
  };
}

/**
 * Everything that can be done to an expense, for its row in a list and for
 * its own page. Render `dialogs` once on the page.
 */
export function useExpenseActions({ onChanged }: { onChanged: () => void }) {
  const { can } = useOrganisation();
  const may = {
    manager: can({ role: "manager" }),
    vendors: can(SECTIONS.vendors),
  };
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { busy, act, actOnAll } = useAction();
  const [writing, setWriting] = useState<{
    expense?: Expense;
    vendor?: Vendor | undefined;
  }>();
  const [paying, setPaying] = useState<ActionExpense>();

  /** A row in a list does not have its lines or its version. */
  const edit = async ({ id }: ActionExpense) => {
    const loaded = await act(
      id,
      async () => {
        const expense = await getExpense(id);
        return { expense, vendor: await getVendor(expense.vendor_id) };
      },
      ""
    );
    if (loaded) setWriting(loaded.answer);
  };

  const cancel = async (expense: ActionExpense) => {
    const yes = await confirm({
      title: `Cancel ${expense.expense_reference}?`,
      body: `You no longer owe it and it leaves every total. It stays in the list.${expense.purchase_order_id ? " What it billed can be billed again from the order." : ""} You cannot undo this.`,
      confirmLabel: "Cancel expense",
      cancelLabel: "Keep it",
      danger: true,
    });
    if (!yes) return;
    const done = await act(
      expense.id,
      () => cancelExpense(expense.id),
      `${expense.expense_reference} is cancelled.`
    );
    if (done) onChanged();
  };

  const duplicate = async (expense: ActionExpense) => {
    const done = await act(
      expense.id,
      () => duplicateExpense(expense.id),
      ({ expense_reference }) =>
        `${expense_reference} is a copy, dated today and not paid.`
    );
    if (done) void navigate(`/expenses/${done.answer.id}`);
  };

  const pdf = (expense: ActionExpense) =>
    downloadPdf("expenses", expense.id, expense.expense_reference);

  const items = (expense: ActionExpense): MenuItems => {
    const allows = expenseAllows(expense, may);
    return [
      allows.pay && {
        label: "Record payment",
        icon: HandCoins,
        onSelect: () => setPaying(expense),
      },
      allows.edit && {
        label: "Edit",
        icon: Pencil,
        onSelect: () => void edit(expense),
      },
      {
        label: "Duplicate",
        icon: Copy,
        onSelect: () => void duplicate(expense),
      },
      {
        label: "Download PDF",
        icon: Download,
        onSelect: () => void act(expense.id, () => pdf(expense), ""),
      },
      allows.cancel && { separator: true },
      allows.cancel && {
        label: "Cancel expense",
        icon: Ban,
        danger: true,
        onSelect: () => void cancel(expense),
      },
    ];
  };

  const dialogs: ReactNode = (
    <>
      {writing && (
        <ExpenseDialog
          {...writing}
          onClose={() => setWriting(undefined)}
          onSaved={() => {
            setWriting(undefined);
            onChanged();
          }}
        />
      )}
      {paying && (
        <PaymentDialog
          side={PAID}
          document={toPayableExpense(paying)}
          onClose={() => setPaying(undefined)}
          onSaved={() => {
            setPaying(undefined);
            onChanged();
          }}
        />
      )}
    </>
  );

  return {
    busy,
    allows: (expense: ActionExpense) => expenseAllows(expense, may),
    items,
    dialogs,
    actOnAll,
    pdf,
    /** Only when it can be said who it is from. */
    add: may.vendors && ((vendor?: Vendor) => setWriting({ vendor })),
    edit: (expense: ActionExpense) => void edit(expense),
    pay: setPaying,
  };
}
