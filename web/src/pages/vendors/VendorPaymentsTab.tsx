import { VendorPayments } from "@/components/expenses/VendorPayments";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";

export default function VendorPaymentsTab() {
  const { vendor } = useVendorOutlet();
  // A new payment changes what is owed: show the list again with it.
  return (
    <VendorPayments
      key={JSON.stringify(vendor.balances)}
      vendorId={vendor.id}
    />
  );
}
