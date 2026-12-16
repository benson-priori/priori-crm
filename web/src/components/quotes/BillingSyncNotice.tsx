import { TriangleAlert } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { useAction } from "@/hooks/useAction";
import { useResource } from "@/hooks/useResource";
import {
  customerName,
  getCustomer,
  syncBillingProfile,
} from "@/services/customers";
import type { Quote } from "@/services/quotes";

/**
 * A quote from the Sales Desk is only issued once accounting has the
 * customer's billing details. This says so, and lets them be confirmed.
 */
export function BillingSyncNotice({ quote }: { quote: Quote }) {
  const { customer_id: id, currency } = quote;
  const loaded = useResource(`customers/${id}`, (signal) =>
    getCustomer(id, signal)
  );
  const { busy, act } = useAction();
  const customer = loaded.data?.customer;
  const profile = customer?.billing_profiles?.find(
    (item) => item.currency === currency
  );
  if (!customer || profile?.synced) return null;

  const confirm = async () => {
    const done = await act(
      currency,
      () => syncBillingProfile(id, currency),
      "The billing details are confirmed."
    );
    if (done) loaded.reload();
  };
  return (
    <div className="mb-4 flex flex-wrap items-center gap-3 rounded-card bg-warn-bg px-5 py-3.5 text-sm text-warn">
      <TriangleAlert size={16} aria-hidden className="shrink-0" />
      <p className="min-w-0 grow basis-60">
        This quote came from the Sales Desk. Before it can be sent, confirm that
        accounting has {customerName(customer)}&apos;s billing details in{" "}
        {currency}.
      </p>
      {profile && (
        <Button
          size="sm"
          pending={Boolean(busy)}
          onClick={() => void confirm()}
        >
          Confirm billing details
        </Button>
      )}
    </div>
  );
}
