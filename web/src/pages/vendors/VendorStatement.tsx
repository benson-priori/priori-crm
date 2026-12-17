import { StatementPanel } from "@/components/statements/StatementPanel";
import { useVendorOutlet } from "@/components/vendors/vendor-outlet";
import { vendorStatement } from "@/components/vendors/vendor-statement";
import { SECTIONS } from "@/lib/sections";
import { useOrganisation } from "@/providers/organisation-context";

export default function VendorStatement() {
  const { can } = useOrganisation();
  const { vendor } = useVendorOutlet();
  return (
    <StatementPanel
      key={JSON.stringify(vendor.balances)}
      source={vendorStatement(vendor, {
        openExpenses: can(SECTIONS.expenses),
        email: can({ role: "manager" }),
      })}
    />
  );
}
