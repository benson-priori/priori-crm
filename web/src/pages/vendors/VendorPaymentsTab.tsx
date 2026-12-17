import { VendorPayments } from "@/components/expenses/VendorPayments";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";

export default function VendorPaymentsTab() {
  const { vendor, changes, reload } = useVendorOutlet();
  return (
    <VendorPayments key={changes} vendorId={vendor.id} onChanged={reload} />
  );
}
