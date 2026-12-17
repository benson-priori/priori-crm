import { Ban, Plus } from "lucide-react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { DateText, Money } from "@/components/ui/Figures";
import { ActionMenu } from "@/components/ui/Menu";
import { Card } from "@/components/ui/Page";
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

/** The payments on one invoice or expense, newest first. */
export function PaymentsCard<T extends CardPayment>({
  payments,
  currency,
  onAdd,
  onVoid,
}: {
  payments: readonly T[];
  currency: string;
  /** Left out when no payment can be recorded now. */
  onAdd?: (() => void) | undefined;
  /** Left out when payments cannot be voided. */
  onVoid?: ((payment: T) => void) | undefined;
}) {
  const newest = payments.toSorted((a, b) =>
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
              {onVoid && !payment.voided_at && (
                <ActionMenu
                  label={`Actions for the payment ${payment.payment_number ?? ""}`}
                  items={[
                    {
                      label: "Void payment",
                      icon: Ban,
                      danger: true,
                      onSelect: () => onVoid(payment),
                    },
                  ]}
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
