import { HandCoins, Plus, Receipt } from "lucide-react";
import { useState } from "react";

import { PaymentDialog } from "@/components/payments/PaymentDialog";
import { RECEIVED } from "@/components/payments/sides";
import { Button, ButtonLink } from "@/components/ui/Button";
import { useExpenseActions } from "@/hooks/useExpenseActions";
import { usePageLink } from "@/hooks/usePageLink";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

/** What is done most, from the first page of the day. */
export function QuickActions({ onSaved }: { onSaved: () => void }) {
  const { can } = useOrganisation();
  const link = usePageLink();
  const [receiving, setReceiving] = useState(false);
  const { add: addExpense, dialogs } = useExpenseActions({ onChanged: onSaved });
  // It starts by choosing who it is for.
  const newInvoice =
    can(SECTIONS.customers) && link(SECTIONS.invoices, undefined, "/new");
  return (
    <>
      {can({ ...SECTIONS.payments, role: "manager" }) && (
        <Button icon={HandCoins} onClick={() => setReceiving(true)}>
          Receive payment
        </Button>
      )}
      {can(SECTIONS.expenses) && addExpense && (
        <Button icon={Receipt} onClick={() => addExpense()}>
          Record expense
        </Button>
      )}
      {newInvoice && (
        <ButtonLink variant="primary" icon={Plus} to={newInvoice}>
          New invoice
        </ButtonLink>
      )}
      {receiving && (
        <PaymentDialog
          side={RECEIVED}
          onClose={() => setReceiving(false)}
          onSaved={() => {
            setReceiving(false);
            onSaved();
          }}
        />
      )}
      {dialogs}
    </>
  );
}
