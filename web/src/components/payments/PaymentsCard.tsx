import { Plus } from "lucide-react";

import type { PaymentSide } from "@/components/payments/sides";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DateText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card } from "@/components/ui/Page";
import { usePaymentVoiding } from "@/hooks/usePaymentVoiding";
import { cn } from "@/lib/cn";
import { methodLabel } from "@/lib/payments";

interface CardPayment {
  id: string;
  payment_number?: string | null;
  payment_date: string;
  payment_method: string;
  reference?: string | null;
  notes?: string | null;
  amount: string;
  voided_at?: string | null;
  void_reason?: string | null;
}

/** The payments on one invoice or expense, newest first, with voided ones. */
export function PaymentsCard({
  side,
  document: { id, currency, payments = [], voided_payments: voided = [] },
  onAdd,
  onChanged,
}: {
  side: PaymentSide;
  document: {
    id: string;
    currency: string;
    payments?: readonly CardPayment[];
    voided_payments?: readonly CardPayment[];
  };
  /** Left out when no payment can be recorded now. */
  onAdd?: (() => void) | undefined;
  onChanged: () => void;
}) {
  const voiding = usePaymentVoiding(side, onChanged);
  const newest = [...payments, ...voided].toSorted((a, b) =>
    b.payment_date.localeCompare(a.payment_date)
  );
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
      {newest.length === 0 ? (
        <p className="text-sm text-muted">None yet.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line text-sm">
          {newest.map((payment) => (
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
              {voiding.allowed(payment) && (
                <ActionMenu
                  label={`Actions for the payment ${payment.payment_number ?? ""}`}
                  items={[
                    voiding.item({ ...payment, documentId: id, currency }),
                  ]}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {voiding.dialog}
    </Card>
  );
}
