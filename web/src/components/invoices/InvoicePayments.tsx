import { useState } from "react";

import { PaymentsCard } from "@/components/payments/PaymentsCard";
import { VoidPaymentDialog } from "@/components/payments/VoidPaymentDialog";
import type { Invoice, Payment } from "@/services/invoices";

/** The payments on one invoice, the voided ones included. */
export function InvoicePayments({
  invoice,
  manager,
  onAdd,
  onChanged,
}: {
  invoice: Invoice;
  manager: boolean;
  /** Left out when no payment can be recorded now. */
  onAdd: (() => void) | undefined;
  onChanged: () => void;
}) {
  const [voiding, setVoiding] = useState<Payment>();
  const { currency } = invoice;
  return (
    <>
      <PaymentsCard
        payments={[
          ...(invoice.payments ?? []),
          ...(invoice.voided_payments ?? []),
        ]}
        currency={currency}
        onAdd={onAdd}
        onVoid={manager ? setVoiding : undefined}
      />
      {voiding && (
        <VoidPaymentDialog
          payment={{
            id: voiding.id,
            invoiceId: invoice.id,
            amount: voiding.amount,
            currency,
          }}
          onClose={() => setVoiding(undefined)}
          onVoided={() => {
            setVoiding(undefined);
            onChanged();
          }}
        />
      )}
    </>
  );
}
