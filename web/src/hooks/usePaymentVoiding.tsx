import { Ban } from "lucide-react";
import { useState } from "react";

import type { PaymentSide } from "@/components/payments/sides";
import { VoidPaymentDialog } from "@/components/payments/VoidPaymentDialog";
import type { MenuItem } from "@/components/ui/Menu";
import { useOrganisation } from "@/providers/organisation-context";

interface Voidable {
  id: string;
  documentId: string;
  amount: string;
  currency: string;
  voided_at?: string | null;
}

/** Voiding a payment from its menu. Only for managers and admins. */
export function usePaymentVoiding(side: PaymentSide, onVoided: () => void) {
  const { can } = useOrganisation();
  const manager = can({ role: "manager" });
  const [voiding, setVoiding] = useState<Voidable>();
  const allowed = ({ voided_at }: Pick<Voidable, "voided_at">) =>
    manager && !voided_at;
  return {
    allowed,
    item: (payment: Voidable): MenuItem | false =>
      allowed(payment) && {
        label: "Void payment",
        icon: Ban,
        danger: true,
        onSelect: () => setVoiding(payment),
      },
    dialog: voiding && (
      <VoidPaymentDialog
        side={side}
        payment={voiding}
        onClose={() => setVoiding(undefined)}
        onVoided={() => {
          setVoiding(undefined);
          onVoided();
        }}
      />
    ),
  };
}
