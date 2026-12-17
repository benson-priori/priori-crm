import { ExpenseList } from "@/components/expenses/ExpenseList";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";

export default function VendorExpensesTab() {
  const { vendor, reload } = useVendorOutlet();
  // A payment or an expense made above the tabs changes what is owed.
  return (
    <ExpenseList
      key={JSON.stringify(vendor.balances)}
      vendor={vendor}
      onChanged={reload}
    />
  );
}
