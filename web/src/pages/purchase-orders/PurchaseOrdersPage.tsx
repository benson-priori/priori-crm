import { Plus } from "lucide-react";

import { PurchaseOrderList } from "@/components/purchase-orders/PurchaseOrderList";
import { ButtonLink } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

export default function PurchaseOrdersPage() {
  const { can } = useOrganisation();
  // It starts with who it is for.
  const add = can(SECTIONS.vendors) && (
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
