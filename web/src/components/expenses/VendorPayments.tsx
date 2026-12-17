import type { ReactNode } from "react";

import { PaymentList } from "@/components/payments/PaymentList";
import { PaymentTotals } from "@/components/payments/PaymentTotals";
import { PAID } from "@/components/payments/sides";
import { useList } from "@/hooks/useList";
import { PAYMENT_FILTERS } from "@/lib/payments";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getExpensePaymentTotals,
  type ExpensePaymentRow,
} from "@/services/expenses";

/** The payments to one vendor. */
export function VendorPayments({
  vendorId,
  onChanged,
  action,
}: {
  vendorId: string;
  /** A payment was voided. Show the payments again with the vendor. */
  onChanged: () => void;
  /** Shown when there are no payments yet. */
  action?: ReactNode;
}) {
  const { can } = useOrganisation();
  const list = useList<ExpensePaymentRow>("expenses/payments", {
    filters: PAYMENT_FILTERS,
    fixed: { vendorId },
  });
  return (
    <>
      {can({ role: "manager" }) && (
        <PaymentTotals
          side={PAID}
          list={list}
          filters={PAYMENT_FILTERS}
          fixed={{ vendorId }}
          load={getExpensePaymentTotals}
        />
      )}
      <PaymentList
        side={PAID}
        list={list}
        document={({ expense_id, expense_reference }) => ({
          id: expense_id,
          reference: expense_reference,
          to: `/expenses/${expense_id}`,
        })}
        onVoided={onChanged}
        empty={{
          title: "No payments yet",
          message: "Payments recorded on their expenses show here.",
          action,
        }}
      />
    </>
  );
}
