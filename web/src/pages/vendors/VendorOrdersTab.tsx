import { PurchaseOrderList } from "@/components/purchase-orders/PurchaseOrderList";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";

export default function VendorOrdersTab() {
  const { vendor } = useVendorOutlet();
  return <PurchaseOrderList vendorId={vendor.id} />;
}
