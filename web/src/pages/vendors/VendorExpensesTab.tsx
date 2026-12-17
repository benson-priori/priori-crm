import { ExpenseList } from "@/components/expenses/ExpenseList";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";

export default function VendorExpensesTab() {
  const { vendor, changes, reload } = useVendorOutlet();
  return <ExpenseList key={changes} vendor={vendor} onChanged={reload} />;
}
