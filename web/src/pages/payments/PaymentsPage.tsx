import { Plus } from "lucide-react";
import { useState } from "react";

import { PaymentDialog } from "@/components/payments/PaymentDialog";
import { PaymentList } from "@/components/payments/PaymentList";
import { Button } from "@/components/ui/Button";
import { FigureStrip, MoneyList } from "@/components/ui/Facts";
import { PageHeader } from "@/components/ui/Page";
import type { List } from "@/hooks/useList";
import { useResource } from "@/hooks/useResource";
import { plural } from "@/lib/formats";
import { useOrganisation } from "@/providers/organisation-context";
import { getPaymentTotals, type PaymentRow } from "@/services/invoices";

/** Every payment received, whichever invoice it was for. */
export default function PaymentsPage() {
  const { can } = useOrganisation();
  const manager = can({ role: "manager" });
  const [adding, setAdding] = useState(false);
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((previous) => previous + 1);
  const add = manager && (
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
      <PaymentList
        version={version}
        onChanged={refresh}
        action={add}
        above={(list) => manager && <Received list={list} version={version} />}
      />
      {adding && (
        <PaymentDialog
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            refresh();
          }}
        />
      )}
    </>
  );
}

/** What the payments in the list add up to, per currency. */
function Received({
  list,
  version,
}: {
  list: List<PaymentRow>;
  version: number;
}) {
  const query = Object.fromEntries(
    ["state", "currency", "method", "dateFrom", "dateTo", "search"].map(
      (name) => [name, list.filter(name)]
    )
  );
  const totals = useResource(
    `payment-totals?${JSON.stringify(query)}#${version}`,
    (signal) => getPaymentTotals(query, signal)
  );
  if (!totals.data?.length) return null;
  const voided = list.filter("state") === "voided";
  return (
    <FigureStrip
      label={voided ? "Voided" : "Received"}
      figures={totals.data.map(({ currency, amount, count }) => ({
        label: `${voided ? "Voided" : "Received"} in ${currency}`,
        value: <MoneyList amounts={[{ currency, amount }]} />,
        note: plural(count, "payment"),
      }))}
    />
  );
}
