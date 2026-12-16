import { Ban, Plus } from "lucide-react";
import { useState } from "react";

import { VoidPaymentDialog } from "@/components/payments/VoidPaymentDialog";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DateText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card } from "@/components/ui/Page";
import { cn } from "@/lib/cn";
import { methodLabel } from "@/lib/invoices/payments";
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
  const payments = [
    ...(invoice.payments ?? []),
    ...(invoice.voided_payments ?? []),
  ].sort((a, b) => b.payment_date.localeCompare(a.payment_date));
  return (
    <Card
      title="Payments"
      actions={
        onAdd && (
          <Button size="sm" variant="ghost" icon={Plus} onClick={onAdd}>
            Record
          </Button>
        )
      }
    >
      {payments.length === 0 ? (
        <p className="text-sm text-muted">None yet.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line text-sm">
          {payments.map((payment) => (
            <li
              key={payment.id}
              className="flex items-start justify-between gap-2 py-2.5 first:pt-0 last:pb-0"
            >
              <div className="min-w-0">
                <p
                  className={cn(
                    "font-medium",
                    payment.voided_at ? "text-muted line-through" : "text-head"
                  )}
                >
                  <Money amount={payment.amount} currency={currency} />
                </p>
                <p className="text-xs break-words text-muted">
                  <DateText value={payment.payment_date} /> ·{" "}
                  {methodLabel(payment.payment_method)}
                  {payment.reference && ` · ${payment.reference}`}
                </p>
                {payment.notes && (
                  <p className="text-xs break-words text-muted">
                    {payment.notes}
                  </p>
                )}
                {payment.voided_at && (
                  <p className="mt-1 text-xs break-words text-bad">
                    <Badge tone="bad">Voided</Badge> {payment.void_reason}
                  </p>
                )}
              </div>
              {manager && !payment.voided_at && (
                <ActionMenu
                  label={`Actions for the payment ${payment.payment_number ?? ""}`}
                  items={[
                    {
                      label: "Void payment",
                      icon: Ban,
                      danger: true,
                      onSelect: () => setVoiding(payment),
                    },
                  ]}
                />
              )}
            </li>
          ))}
        </ul>
      )}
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
    </Card>
  );
}
