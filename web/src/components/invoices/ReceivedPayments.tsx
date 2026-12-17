import { Ban, ReceiptText } from "lucide-react";
import { useState, type ReactNode } from "react";

import { PaymentList } from "@/components/payments/PaymentList";
import { PaymentTotals } from "@/components/payments/PaymentTotals";
import { VoidPaymentDialog } from "@/components/payments/VoidPaymentDialog";
import { useList } from "@/hooks/useList";
import { DATE_FILTERS } from "@/lib/filters";
import { useOrganisation } from "@/providers/organisation-context";
import { getPaymentTotals, type PaymentRow } from "@/services/invoices";

const FILTERS = ["state", "currency", "method", ...DATE_FILTERS];

const STATES = [
  { value: "", label: "Received" },
  { value: "voided", label: "Voided" },
];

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
  const manager = can({ role: "manager" });
  const [voiding, setVoiding] = useState<PaymentRow>();
  const [version, setVersion] = useState(0);
  const list = useList<PaymentRow>("invoices/payments", {
    filters: FILTERS,
    ...(customerId && { fixed: { customerId } }),
  });
  return (
    <>
      {manager && !customerId && (
        <PaymentTotals
          key={version}
          list={list}
          filters={FILTERS}
          load={getPaymentTotals}
          label={list.filter("state") === "voided" ? "Voided" : "Received"}
        />
      )}
      <PaymentList
        list={list}
        tabs={STATES}
        dateHeader="Received"
        document={({ invoice_id, invoice_reference }) => ({
          reference: invoice_reference,
          to: `/invoices/${invoice_id}`,
        })}
        party={
          customerId
            ? undefined
            : { header: "Customer", name: ({ customer_name }) => customer_name }
        }
        actions={(payment) => [
          {
            label: "Open the invoice",
            icon: ReceiptText,
            to: `/invoices/${payment.invoice_id}`,
          },
          manager &&
            !payment.voided_at && {
              label: "Void payment",
              icon: Ban,
              danger: true,
              onSelect: () => setVoiding(payment),
            },
        ]}
        empty={{
          title: "No payments yet",
          message: "Payments recorded on invoices show here.",
          action,
        }}
      />
      {voiding && (
        <VoidPaymentDialog
          payment={{ ...voiding, invoiceId: voiding.invoice_id }}
          onClose={() => setVoiding(undefined)}
          onVoided={() => {
            setVoiding(undefined);
            list.reload();
            setVersion((previous) => previous + 1);
            onChanged?.();
          }}
        />
      )}
    </>
  );
}
