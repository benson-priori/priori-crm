import { Plus } from "lucide-react";
import { useState } from "react";

import { ReceivedPayments } from "@/components/invoices/ReceivedPayments";
import { PaymentDialog } from "@/components/payments/PaymentDialog";
import { RECEIVED } from "@/components/payments/sides";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { useOrganisation } from "@/providers/organisation-context";

/** Every payment received, whichever invoice it was for. */
export default function PaymentsPage() {
  const { can } = useOrganisation();
  const [adding, setAdding] = useState(false);
  const [version, setVersion] = useState(0);
  const add = can({ role: "manager" }) && (
    <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>
      Record payment
    </Button>
  );
  return (
    <>
      <PageHeader
        title="Payments"
        description="Money received on your invoices"
        actions={add}
      />
      <ReceivedPayments key={version} action={add} />
      {adding && (
        <PaymentDialog
          side={RECEIVED}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            setVersion((previous) => previous + 1);
          }}
        />
      )}
    </>
  );
}
