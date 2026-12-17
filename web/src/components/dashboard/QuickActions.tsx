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
  const expense = useExpenseActions({ onChanged: onSaved });
  // Both start by choosing who it is with.
  const newInvoice =
    can(SECTIONS.customers) && link(SECTIONS.invoices, undefined, "/new");
  return (
    <>
      {can({ ...SECTIONS.payments, role: "manager" }) && (
        <Button icon={HandCoins} onClick={() => setReceiving(true)}>
          Receive payment
        </Button>
      )}
      {can(SECTIONS.expenses) && can(SECTIONS.vendors) && (
        <Button icon={Receipt} onClick={() => expense.add()}>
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
      {expense.dialogs}
    </>
  );
}
