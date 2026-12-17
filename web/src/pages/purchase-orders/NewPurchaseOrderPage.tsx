import { NewForVendor } from "@/components/documents/WriteDocument";
import { PurchaseOrderEditor } from "@/components/purchase-orders/PurchaseOrderEditor";
import { createPurchaseOrder } from "@/services/purchase-orders";

export default function NewPurchaseOrderPage() {
  return (
    <NewForVendor title="New purchase order">
      {(vendor) => (
        <PurchaseOrderEditor vendor={vendor} save={createPurchaseOrder} />
      )}
    </NewForVendor>
  );
}
