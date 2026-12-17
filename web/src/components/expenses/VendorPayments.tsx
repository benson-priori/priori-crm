import { Receipt } from "lucide-react";
import type { ReactNode } from "react";

import { PaymentList } from "@/components/payments/PaymentList";
import { PaymentTotals } from "@/components/payments/PaymentTotals";
import { useList } from "@/hooks/useList";
import { DATE_FILTERS } from "@/lib/filters";
import { useOrganisation } from "@/providers/organisation-context";
import {
  getExpensePaymentTotals,
  type ExpensePaymentRow,
} from "@/services/expenses";

const FILTERS = ["currency", "method", ...DATE_FILTERS];

/** The payments to one vendor. */
export function VendorPayments({
  vendorId,
  action,
}: {
  vendorId: string;
  /** Shown when there are no payments yet. */
  action?: ReactNode;
}) {
  const { can } = useOrganisation();
  const list = useList<ExpensePaymentRow>("expenses/payments", {
    filters: FILTERS,
    fixed: { vendorId },
  });
  return (
    <>
      {can({ role: "manager" }) && (
        <PaymentTotals
          list={list}
          filters={FILTERS}
          fixed={{ vendorId }}
          load={getExpensePaymentTotals}
          label="Paid"
        />
      )}
      <PaymentList
        list={list}
        dateHeader="Paid"
        document={({ expense_id, expense_reference }) => ({
          reference: expense_reference,
          to: `/expenses/${expense_id}`,
        })}
        actions={({ expense_id }) => [
          {
            label: "Open the expense",
            icon: Receipt,
            to: `/expenses/${expense_id}`,
          },
        ]}
        empty={{
          title: "No payments yet",
          message: "Payments recorded on their expenses show here.",
          action,
        }}
      />
    </>
  );
}
