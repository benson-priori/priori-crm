import { Plus } from "lucide-react";

import { PurchaseOrderList } from "@/components/purchase-orders/PurchaseOrderList";
import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";

export default function PurchaseOrdersPage() {
  const add = (
    <ButtonLink to="/purchase-orders/new" variant="primary" icon={Plus}>
      New purchase order
    </ButtonLink>
  );
  return (
    <>
      <PageHeader
        title="Purchase Orders"
        description="What you asked vendors for. You owe it once it is billed."
        actions={add}
      />
      <PurchaseOrderList action={add} />
    </>
  );
}
