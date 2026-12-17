import { useState, type ReactNode } from "react";

import { PaymentList } from "@/components/payments/PaymentList";
import { PaymentTotals } from "@/components/payments/PaymentTotals";
import { RECEIVED } from "@/components/payments/sides";
import { useList } from "@/hooks/useList";
import { PAYMENT_FILTERS } from "@/lib/payments";
import { useOrganisation } from "@/providers/organisation-context";
import { getPaymentTotals, type PaymentRow } from "@/services/invoices";

/** The payments on every invoice, or on those of one customer. */
export function ReceivedPayments({
  customerId,
  onChanged,
  action,
}: {
  customerId?: string | undefined;
  onChanged?: () => void;
  /** Shown when there are no payments yet. */
  action?: ReactNode;
}) {
  const { can } = useOrganisation();
  const [version, setVersion] = useState(0);
  const list = useList<PaymentRow>("invoices/payments", {
    filters: PAYMENT_FILTERS,
    ...(customerId && { fixed: { customerId } }),
  });
  return (
    <>
      {can({ role: "manager" }) && !customerId && (
        <PaymentTotals
          key={version}
          side={RECEIVED}
          list={list}
          filters={PAYMENT_FILTERS}
          load={getPaymentTotals}
        />
      )}
      <PaymentList
        side={RECEIVED}
        list={list}
        document={({ invoice_id, invoice_reference }) => ({
          id: invoice_id,
          reference: invoice_reference,
          to: `/invoices/${invoice_id}`,
        })}
        party={
          customerId
            ? undefined
            : { header: "Customer", name: ({ customer_name }) => customer_name }
        }
        onVoided={() => {
          setVersion((previous) => previous + 1);
          onChanged?.();
        }}
        empty={{
          title: "No payments yet",
          message: "Payments recorded on invoices show here.",
          action,
        }}
      />
    </>
  );
}
